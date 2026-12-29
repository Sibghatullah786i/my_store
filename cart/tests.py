import json

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from .models import Cart, CartItem
from store.models import Category, Product


class CartQuantityValidationTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="customer", password="pass12345")
        self.client.force_login(self.user)
        category = Category.objects.create(name="Groceries")
        self.product = Product.objects.create(
            category=category,
            name="Rice",
            price="25.00",
            stock=7,
        )
        cart = Cart.objects.create(user=self.user)
        self.item = CartItem.objects.create(
            cart=cart,
            product=self.product,
            quantity=2,
        )

    def test_invalid_quantities_return_bad_request_for_add_and_update(self):
        invalid_bodies = [
            b'{"quantity":',
            json.dumps({"quantity": "many"}).encode("utf-8"),
            json.dumps({"quantity": -1}).encode("utf-8"),
        ]
        endpoints = [
            reverse("cart:cart_add", args=[self.product.id]),
            reverse("cart:cart_update", args=[self.item.id]),
        ]

        for endpoint in endpoints:
            for body in invalid_bodies:
                with self.subTest(endpoint=endpoint, body=body):
                    response = self.client.post(
                        endpoint,
                        body,
                        content_type="application/json",
                    )

                    self.assertEqual(response.status_code, 400)
                    self.assertIn("error", response.json())

        self.item.refresh_from_db()
        self.assertEqual(self.item.quantity, 2)
