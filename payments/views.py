from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import F
from django.http import HttpResponse, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.csrf import csrf_exempt
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from cart.models import Cart
from orders.models import Order
from store.models import Product
from .models import Transaction
from .safepay_service import (
    SafepayError,
    create_checkout_session,
    verify_success_signature,
    verify_webhook,
)
from .safepay_passport_v1_service import create_passport_v1_checkout


class InsufficientStock(Exception):
    pass


def _callback_matches(order, txn, gateway, reference, amount):
    if not txn or txn.gateway != gateway:
        return False
    if txn.txn_ref != reference:
        return False
    if txn.amount != order.total_amount:
        return False

    try:
        confirmed_amount = Decimal(str(amount))
    except (InvalidOperation, TypeError, ValueError):
        return False
    return confirmed_amount.is_finite() and confirmed_amount == order.total_amount


def _finalize_callback(order, gateway, reference, amount, verified, succeeded, data):
    if not verified:
        return False

    try:
        with transaction.atomic():
            locked_order = Order.objects.select_for_update().get(pk=order.pk)
            txn = (
                locked_order.transactions.select_for_update()
                .filter(gateway=gateway, txn_ref=reference)
                .order_by("-created_at", "-pk")
                .first()
            )
            if not _callback_matches(locked_order, txn, gateway, reference, amount):
                return False

            if locked_order.status == "Paid" and txn.status == "Success":
                return True
            if locked_order.status != "Pending" or txn.status != "Pending":
                return False

            if not succeeded:
                locked_order.status = "Failed"
                locked_order.save(update_fields=["status", "updated_at"])
                txn.status = "Failed"
                txn.raw_response = str(data)
                txn.save(update_fields=["status", "raw_response"])
                return False

            items = list(locked_order.items.all())
            for item in items:
                if item.product_id is None:
                    raise InsufficientStock
                updated = Product.objects.filter(
                    pk=item.product_id, stock__gte=item.quantity
                ).update(stock=F("stock") - item.quantity)
                if not updated:
                    raise InsufficientStock

            locked_order.status = "Paid"
            locked_order.save(update_fields=["status", "updated_at"])
            txn.status = "Success"
            txn.raw_response = str(data)
            txn.save(update_fields=["status", "raw_response"])
            cart = Cart.objects.filter(user=locked_order.user).first()
            if cart:
                cart.items.all().delete()
            return True
    except InsufficientStock:
        with transaction.atomic():
            locked_order = Order.objects.select_for_update().get(pk=order.pk)
            txn = (
                locked_order.transactions.select_for_update()
                .filter(gateway=gateway, txn_ref=reference)
                .order_by("-created_at", "-pk")
                .first()
            )
            if locked_order.status == "Pending" and txn and txn.status == "Pending":
                locked_order.status = "Failed"
                locked_order.save(update_fields=["status", "updated_at"])
                txn.status = "Success"
                txn.raw_response = str(data)
                txn.save(update_fields=["status", "raw_response"])
        return False


@login_required
def payment_select(request, order_id):
    order = get_object_or_404(Order, id=order_id, user=request.user, status="Pending")
    if request.method == "POST":
        success_url, cancel_url = _safepay_return_urls(request, order)
        try:
            checkout_url, _ = _start_safepay_session(
                order, success_url, cancel_url
            )
        except SafepayError as exc:
            return render(
                request,
                "payments/payment_select.html",
                {"order": order, "payment_error": str(exc)},
                status=502,
            )
        return redirect(checkout_url)

    return render(request, "payments/payment_select.html", {"order": order})


def _safepay_return_urls(request, order):
    success_url = request.build_absolute_uri(
        reverse("payments:safepay_return", args=[order.id])
    )
    cancel_url = request.build_absolute_uri(
        reverse("payments:safepay_cancel", args=[order.id])
    )
    return success_url, cancel_url


def _start_safepay_session(order, success_url, cancel_url):
    if settings.SAFEPAY_ENV == "sandbox":
        checkout_url, tracker = create_passport_v1_checkout(
            order, success_url, cancel_url
        )
    else:
        checkout_url, tracker = create_checkout_session(
            order, success_url, cancel_url
        )
    Transaction.objects.create(
        order=order,
        gateway="Safepay",
        txn_ref=tracker,
        amount=order.total_amount,
        status="Pending",
    )
    order.payment_method = "Safepay"
    order.save(update_fields=["payment_method"])
    return checkout_url, tracker


class SafepayCheckoutSessionView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, order_id):
        order = get_object_or_404(
            Order, id=order_id, user=request.user, status="Pending"
        )
        try:
            success_url, cancel_url = _safepay_return_urls(request, order)
            checkout_url, _ = _start_safepay_session(
                order, success_url, cancel_url
            )
        except SafepayError as exc:
            return Response({"detail": str(exc)}, status=502)

        return Response({"checkout_url": checkout_url}, status=201)


@csrf_exempt
def safepay_return(request, order_id):
    if request.method not in ("POST", "GET"):
        return HttpResponse(status=405)

    source = request.POST if request.method == "POST" else request.GET
    signature = source.get("sig")
    if signature and not verify_success_signature(source.get("tracker"), signature):
        return HttpResponseBadRequest("Invalid Safepay return signature.")

    order = get_object_or_404(Order, pk=order_id)
    if request.user.is_authenticated and order.user_id == request.user.pk:
        if order.status == "Paid":
            return redirect("orders:order_success", order_id=order.id)
        if order.status == "Failed":
            return redirect("payments:payment_failed", order_id=order.id)
        return render(request, "payments/payment_processing.html", {"order": order})

    return render(request, "payments/payment_processing.html")


def safepay_cancel(request, order_id):
    order = Order.objects.filter(pk=order_id).first()
    if (
        order
        and request.user.is_authenticated
        and order.user_id == request.user.pk
    ):
        return render(request, "payments/payment_cancelled.html", {"order": order})
    return render(request, "payments/payment_cancelled.html")


@csrf_exempt
def safepay_webhook(request):
    if request.method != "POST":
        return HttpResponse(status=405)

    event = verify_webhook(
        request.body,
        request.headers.get("X-SFPY-SIGNATURE", ""),
    )
    if event is None:
        return HttpResponseBadRequest("Invalid Safepay webhook signature or payload.")

    event_data = event["data"]
    legacy_notification = event_data.get("notification")
    is_legacy_event = isinstance(legacy_notification, dict)
    notification = legacy_notification if is_legacy_event else event_data
    event_type = event.get("type")
    if is_legacy_event:
        event_type = event_type or event_data.get("type")
        if event_type != "payment:created":
            return HttpResponse(status=200)
    elif event_type != "payment.succeeded":
        return HttpResponse(status=200)

    success_state = "PAID" if is_legacy_event else "TRACKER_ENDED"
    if notification.get("state") != success_state:
        return HttpResponse(status=200)

    metadata = notification.get("metadata")
    order_reference = metadata.get("order_id") if isinstance(metadata, dict) else None
    amount = notification.get("amount")
    currency = notification.get("currency")
    if (
        not order_reference
        or not notification.get("tracker")
        or amount is None
        or currency != "PKR"
    ):
        return HttpResponseBadRequest("Safepay payment details are incomplete.")

    try:
        confirmed_amount = Decimal(str(amount))
    except (InvalidOperation, TypeError, ValueError):
        return HttpResponseBadRequest("Invalid Safepay payment amount.")
    if not confirmed_amount.is_finite():
        return HttpResponseBadRequest("Invalid Safepay payment amount.")
    if not is_legacy_event:
        confirmed_amount /= 100

    order = Order.objects.filter(order_reference=order_reference).first()
    if order is None:
        return HttpResponseBadRequest("Unknown Safepay order reference.")

    transaction_reference = notification["tracker"]
    # Older transactions stored the merchant order reference in txn_ref.
    if (
        is_legacy_event
        and not Transaction.objects.filter(
            order=order,
            gateway="Safepay",
            txn_ref=transaction_reference,
        ).exists()
    ):
        transaction_reference = order_reference

    completed = _finalize_callback(
        order=order,
        gateway="Safepay",
        reference=transaction_reference,
        amount=confirmed_amount,
        verified=True,
        succeeded=True,
        data=event_data,
    )
    order.refresh_from_db(fields=["status"])
    if completed or order.status in ("Paid", "Failed", "Cancelled"):
        return HttpResponse(status=200)
    return HttpResponseBadRequest("Safepay payment did not match a pending order.")


@login_required
def payment_failed(request, order_id):
    order = get_object_or_404(Order, id=order_id, user=request.user)
    return render(request, "payments/payment_failed.html", {"order": order})
