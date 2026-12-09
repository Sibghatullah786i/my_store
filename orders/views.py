from django.shortcuts import render, redirect, get_object_or_404
from django.http import JsonResponse
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db import transaction
from cart.models import Cart
from .models import Order, OrderItem
from .forms import CheckoutForm


@login_required
def checkout_view(request):
    cart = Cart.objects.filter(user=request.user).first()

    if not cart or cart.items.count() == 0:
        messages.warning(request, "Your cart is empty.")
        return redirect("cart:cart_detail")

    if request.method == "POST":
        form = CheckoutForm(request.POST)
        if form.is_valid():
            with transaction.atomic():
                order = form.save(commit=False)
                order.user = request.user
                order.total_amount = cart.total
                order.status = "Pending"
                order.save()

                for cart_item in cart.items.all():
                    OrderItem.objects.create(
                        order=order,
                        product=cart_item.product,
                        product_name=cart_item.product.name,
                        price=cart_item.product.discounted_price,
                        quantity=cart_item.quantity,
                    )

                # cart is cleared only after successful payment confirmation,
                # not here — see payments app callback views
                request.session["pending_order_id"] = order.id

            return redirect("payments:payment_select", order_id=order.id)
    else:
        # pre-fill from profile if available
        initial = {}
        if hasattr(request.user, "profile"):
            initial = {
                "full_name": request.user.first_name or request.user.username,
                "phone_number": request.user.profile.phone_number,
                "address_line": request.user.profile.address_line,
                "city": request.user.profile.city,
            }
        form = CheckoutForm(initial=initial)

    return render(request, "orders/checkout.html", {"form": form, "cart": cart})


@login_required
def order_success(request, order_id):
    order = get_object_or_404(Order, id=order_id, user=request.user)
    return render(request, "orders/order_success.html", {"order": order})


@login_required
def order_detail(request, order_id):
    order = get_object_or_404(Order, id=order_id, user=request.user)
    return render(request, "orders/order_detail.html", {"order": order})


@login_required
def order_status_json(request, order_id):
    """Polled by payment.js on the processing page."""
    order = get_object_or_404(Order, id=order_id, user=request.user)
    return JsonResponse({"status": order.status})
