from decimal import Decimal

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from cart.models import Cart, CartItem
from store.models import Category, Product

from .models import Order


class CheckoutAndOwnershipTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="buyer", password="pass12345")
        self.other_user = User.objects.create_user(username="other", password="pass12345")
        self.category = Category.objects.create(name="Groceries")
        self.product = Product.objects.create(
            category=self.category,
            name="Rice",
            price=Decimal("25.00"),
            stock=1,
        )
        self.cart = Cart.objects.create(user=self.user)
        CartItem.objects.create(cart=self.cart, product=self.product, quantity=2)

    def test_checkout_rejects_quantity_above_current_stock(self):
        self.client.force_login(self.user)
        response = self.client.post(
            reverse("orders:checkout"),
            {
                "full_name": "Buyer",
                "phone_number": "03001234567",
                "address_line": "1 Main Street",
                "city": "Lahore",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(Order.objects.count(), 0)
        self.assertContains(response, "no longer have enough stock")

    def test_checkout_creates_order_using_locked_product_price(self):
        self.product.stock = 3
        self.product.discount_percent = 20
        self.product.save(update_fields=["stock", "discount_percent"])
        self.client.force_login(self.user)

        response = self.client.post(
            reverse("orders:checkout"),
            {
                "full_name": "Buyer",
                "phone_number": "03001234567",
                "address_line": "1 Main Street",
                "city": "Lahore",
            },
        )

        order = Order.objects.get()
        self.assertRedirects(
            response,
            reverse("payments:payment_select", args=[order.id]),
            fetch_redirect_response=False,
        )
        self.assertEqual(order.total_amount, Decimal("40.00"))
        self.assertEqual(order.items.get().price, Decimal("20.00"))

    def test_order_detail_is_not_visible_to_another_user(self):
        order = Order.objects.create(
            user=self.user,
            full_name="Buyer",
            phone_number="03001234567",
            address_line="1 Main Street",
            city="Lahore",
            total_amount=Decimal("25.00"),
        )
        self.client.force_login(self.other_user)

        response = self.client.get(reverse("orders:order_detail", args=[order.id]))

        self.assertEqual(response.status_code, 404)

