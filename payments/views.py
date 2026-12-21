from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.db.models import F
from django.shortcuts import render, get_object_or_404, redirect
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.views.decorators.csrf import csrf_exempt
from orders.models import Order
from cart.models import Cart
from store.models import Product
from .models import Transaction
from .utils import (
    build_jazzcash_payload, verify_jazzcash_response, get_jazzcash_gateway_url,
    build_easypaisa_payload, verify_easypaisa_response, get_easypaisa_gateway_url,
)


class InsufficientStock(Exception):
    pass


def _callback_matches(order, txn, gateway, reference, amount):
    if not txn or txn.gateway != gateway:
        return False
    if reference != order.order_reference or txn.txn_ref != order.order_reference:
        return False
    if txn.amount != order.total_amount:
        return False

    if gateway == "JazzCash":
        return amount == str(int(order.total_amount * 100))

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
        # The gateway has confirmed payment, but the order cannot be fulfilled.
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
    return render(request, "payments/payment_select.html", {"order": order})


@login_required
def payment_redirect(request, order_id):
    """
    Handles the form submit from payment_select.html. Builds the hashed
    payload for whichever gateway was chosen, logs a Transaction, then
    renders payment_processing.html which auto-submits an HTML form
    (via JS) to the gateway's hosted checkout URL.
    """
    order = get_object_or_404(Order, id=order_id, user=request.user, status="Pending")
    gateway = request.POST.get("gateway")

    if gateway == "JazzCash":
        payload = build_jazzcash_payload(order)
        gateway_url = get_jazzcash_gateway_url()
    elif gateway == "EasyPaisa":
        payload = build_easypaisa_payload(order)
        gateway_url = get_easypaisa_gateway_url()
    else:
        messages.error(request, "Please select a valid payment method.")
        return redirect("payments:payment_select", order_id=order.id)

    Transaction.objects.create(
        order=order,
        gateway=gateway,
        txn_ref=order.order_reference,
        amount=order.total_amount,
        status="Pending",
    )
    order.payment_method = gateway
    order.save()

    return render(request, "payments/payment_processing.html", {
        "gateway_url": gateway_url,
        "payload": payload,
    })


@csrf_exempt  # gateways POST back from their own domain, no Django CSRF token available
def jazzcash_callback(request):
    if request.method != "POST":
        return redirect("store:home")

    data = request.POST.dict()
    order_ref = data.get("pp_TxnRefNo")
    order = get_object_or_404(Order, order_reference=order_ref)
    response_code = data.get("pp_ResponseCode")
    completed = _finalize_callback(
        order=order,
        gateway="JazzCash",
        reference=order_ref,
        amount=data.get("pp_Amount"),
        verified=verify_jazzcash_response(data),
        succeeded=response_code == "000",
        data=data,
    )
    if completed:
        return redirect("orders:order_success", order_id=order.id)
    return redirect("payments:payment_failed", order_id=order.id)


@csrf_exempt
def easypaisa_callback(request):
    if request.method != "POST":
        return redirect("store:home")

    data = request.POST.dict()
    order_ref = data.get("orderRefNum")
    order = get_object_or_404(Order, order_reference=order_ref)
    status = data.get("status")  # confirm exact success value against your docs, e.g. "0000" or "SUCCESS"
    completed = _finalize_callback(
        order=order,
        gateway="EasyPaisa",
        reference=order_ref,
        amount=data.get("amount"),
        verified=verify_easypaisa_response(data),
        succeeded=status in ("0000", "SUCCESS"),
        data=data,
    )
    if completed:
        return redirect("orders:order_success", order_id=order.id)
    return redirect("payments:payment_failed", order_id=order.id)


@login_required
def payment_failed(request, order_id):
    order = get_object_or_404(Order, id=order_id, user=request.user)
    return render(request, "payments/payment_failed.html", {"order": order})
