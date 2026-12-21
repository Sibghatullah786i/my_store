from django.shortcuts import render, redirect, get_object_or_404
from django.http import JsonResponse
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db import transaction
from store.models import Product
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
            insufficient_stock = False
            with transaction.atomic():
                cart_items = list(cart.items.order_by("product_id"))
                product_ids = [item.product_id for item in cart_items]
                products = {
                    product.pk: product
                    for product in Product.objects.select_for_update()
                    .filter(pk__in=product_ids)
                    .order_by("pk")
                }

                if not cart_items or any(
                    item.product_id not in products
                    or not products[item.product_id].is_active
                    or products[item.product_id].stock < item.quantity
                    for item in cart_items
                ):
                    insufficient_stock = True
                else:
                    order = form.save(commit=False)
                    order.user = request.user
                    order.total_amount = sum(
                        (
                            products[item.product_id].discounted_price * item.quantity
                            for item in cart_items
                        ),
                        start=0,
                    )
                    order.status = "Pending"
                    order.save()

                    for cart_item in cart_items:
                        product = products[cart_item.product_id]
                        OrderItem.objects.create(
                            order=order,
                            product=product,
                            product_name=product.name,
                            price=product.discounted_price,
                            quantity=cart_item.quantity,
                        )

                    # The stock is rechecked and decremented after payment confirmation.
                    request.session["pending_order_id"] = order.id

            if insufficient_stock:
                messages.error(
                    request,
                    "One or more items no longer have enough stock. Update your cart and try again.",
                )
                return render(request, "orders/checkout.html", {"form": form, "cart": cart})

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
