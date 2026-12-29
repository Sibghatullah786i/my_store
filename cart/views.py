import json
from django.shortcuts import render, get_object_or_404
from django.http import JsonResponse
from django.views.decorators.http import require_POST
from django.contrib.auth.decorators import login_required
from store.models import Product
from .models import Cart, CartItem


def _quantity_from_request(request):
    try:
        data = json.loads(request.body or b"{}")
    except (UnicodeDecodeError, ValueError):
        return None

    if not isinstance(data, dict):
        return None

    quantity = data.get("quantity", 1)
    if isinstance(quantity, bool) or not isinstance(quantity, (int, str)):
        return None
    try:
        quantity = int(quantity)
    except ValueError:
        return None
    if quantity < 1:
        return None
    return quantity


def get_or_create_cart(request):
    cart, _ = Cart.objects.get_or_create(user=request.user)
    return cart
@login_required
def cart_detail(request):
    cart = get_or_create_cart(request)
    return render(request, "cart/cart_detail.html", {"cart": cart})
@login_required
@require_POST
def cart_add(request, product_id):
    product = get_object_or_404(Product, id=product_id, is_active=True)
    quantity = _quantity_from_request(request)
    if quantity is None:
        return JsonResponse(
            {"error": "Quantity must be a positive whole number."}, status=400
        )

    cart = get_or_create_cart(request)
    item, created = CartItem.objects.get_or_create(cart=cart, product=product)

    if not created:
        item.quantity += quantity
    else:
        item.quantity = quantity

    # don't let quantity exceed stock
    item.quantity = min(item.quantity, product.stock) if product.stock else item.quantity
    item.save()

    return JsonResponse({
        "message": f"{product.name} added to cart",
        "cart_count": cart.total_items,
    })


@login_required
@require_POST
def cart_update(request, item_id):
    item = get_object_or_404(CartItem, id=item_id, cart__user=request.user)
    quantity = _quantity_from_request(request)
    if quantity is None:
        return JsonResponse(
            {"error": "Quantity must be a positive whole number."}, status=400
        )

    quantity = max(1, min(quantity, item.product.stock or quantity))
    item.quantity = quantity
    item.save()

    cart = item.cart
    return JsonResponse({
        "item_subtotal": f"{item.subtotal:.2f}",
        "cart_total": f"{cart.total:.2f}",
        "cart_count": cart.total_items,
    })


@login_required
@require_POST
def cart_remove(request, item_id):
    item = get_object_or_404(CartItem, id=item_id, cart__user=request.user)
    cart = item.cart
    item.delete()

    return JsonResponse({
        "cart_total": f"{cart.total:.2f}",
        "cart_count": cart.total_items,
    })
