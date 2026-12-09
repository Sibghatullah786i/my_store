from django.shortcuts import render, get_object_or_404, redirect
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.views.decorators.csrf import csrf_exempt
from orders.models import Order
from cart.models import Cart
from .models import Transaction
from .utils import (
    build_jazzcash_payload, verify_jazzcash_response, get_jazzcash_gateway_url,
    build_easypaisa_payload, verify_easypaisa_response, get_easypaisa_gateway_url,
)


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
    txn = order.transactions.filter(gateway="JazzCash").last()

    is_valid = verify_jazzcash_response(data)
    response_code = data.get("pp_ResponseCode")

    if is_valid and response_code == "000":
        order.status = "Paid"
        order.save()
        if txn:
            txn.status = "Success"
            txn.raw_response = str(data)
            txn.save()
        cart = Cart.objects.filter(user=order.user).first()
        if cart:
            cart.items.all().delete()
        return redirect("orders:order_success", order_id=order.id)
    else:
        order.status = "Failed"
        order.save()
        if txn:
            txn.status = "Failed"
            txn.raw_response = str(data)
            txn.save()
        return redirect("payments:payment_failed", order_id=order.id)


@csrf_exempt
def easypaisa_callback(request):
    if request.method != "POST":
        return redirect("store:home")

    data = request.POST.dict()
    order_ref = data.get("orderRefNum")
    order = get_object_or_404(Order, order_reference=order_ref)
    txn = order.transactions.filter(gateway="EasyPaisa").last()

    is_valid = verify_easypaisa_response(data)
    status = data.get("status")  # confirm exact success value against your docs, e.g. "0000" or "SUCCESS"

    if is_valid and status in ("0000", "SUCCESS"):
        order.status = "Paid"
        order.save()
        if txn:
            txn.status = "Success"
            txn.raw_response = str(data)
            txn.save()
        cart = Cart.objects.filter(user=order.user).first()
        if cart:
            cart.items.all().delete()
        return redirect("orders:order_success", order_id=order.id)
    else:
        order.status = "Failed"
        order.save()
        if txn:
            txn.status = "Failed"
            txn.raw_response = str(data)
            txn.save()
        return redirect("payments:payment_failed", order_id=order.id)


@login_required
def payment_failed(request, order_id):
    order = get_object_or_404(Order, id=order_id, user=request.user)
    return render(request, "payments/payment_failed.html", {"order": order})
