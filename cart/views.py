import json
from django.shortcuts import render, get_object_or_404
from django.http import JsonResponse
from django.views.decorators.http import require_POST
from django.contrib.auth.decorators import login_required
from store.models import Product
from .models import Cart, CartItem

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
    data = json.loads(request.body or "{}")
    quantity = int(data.get("quantity", 1))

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
    data = json.loads(request.body or "{}")
    quantity = int(data.get("quantity", 1))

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
