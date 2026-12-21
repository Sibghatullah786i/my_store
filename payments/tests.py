from decimal import Decimal

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from cart.models import Cart, CartItem
from orders.models import Order, OrderItem
from store.models import Category, Product

from .models import Transaction
from .utils import generate_easypaisa_hash, generate_jazzcash_hash


class PaymentCallbackTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="customer", password="pass12345")
        self.category = Category.objects.create(name="Groceries")
        self.product = Product.objects.create(
            category=self.category,
            name="Rice",
            price=Decimal("25.00"),
            stock=7,
        )
        self.order = Order.objects.create(
            user=self.user,
            full_name="Customer",
            phone_number="03001234567",
            address_line="1 Main Street",
            city="Lahore",
            status="Pending",
            total_amount=Decimal("50.00"),
        )
        OrderItem.objects.create(
            order=self.order,
            product=self.product,
            product_name=self.product.name,
            price=Decimal("25.00"),
            quantity=2,
        )
        self.cart = Cart.objects.create(user=self.user)
        CartItem.objects.create(cart=self.cart, product=self.product, quantity=2)

    def jazzcash_response(self, amount="5000"):
        data = {
            "pp_TxnRefNo": self.order.order_reference,
            "pp_Amount": amount,
            "pp_ResponseCode": "000",
        }
        data["pp_SecureHash"] = generate_jazzcash_hash(data)
        return data

    def test_valid_jazzcash_callback_updates_stock_once(self):
        Transaction.objects.create(
            order=self.order,
            gateway="JazzCash",
            txn_ref=self.order.order_reference,
            amount=self.order.total_amount,
        )
        callback_url = reverse("payments:jazzcash_callback")

        response = self.client.post(callback_url, self.jazzcash_response())
        self.assertEqual(response.status_code, 302)
        self.order.refresh_from_db()
        self.product.refresh_from_db()
        self.assertEqual(self.order.status, "Paid")
        self.assertEqual(self.product.stock, 5)
        self.assertFalse(self.cart.items.exists())

        self.client.post(callback_url, self.jazzcash_response())
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 5)

    def test_jazzcash_callback_rejects_bad_signature_and_amount(self):
        Transaction.objects.create(
            order=self.order,
            gateway="JazzCash",
            txn_ref=self.order.order_reference,
            amount=self.order.total_amount,
        )
        callback_url = reverse("payments:jazzcash_callback")

        invalid_signature = self.jazzcash_response()
        invalid_signature["pp_SecureHash"] = "invalid"
        self.client.post(callback_url, invalid_signature)

        self.client.post(callback_url, self.jazzcash_response(amount="4999"))
        self.order.refresh_from_db()
        self.product.refresh_from_db()
        self.assertEqual(self.order.status, "Pending")
        self.assertEqual(self.product.stock, 7)

    def test_jazzcash_callback_rejects_unexpected_transaction_reference(self):
        Transaction.objects.create(
            order=self.order,
            gateway="JazzCash",
            txn_ref="OTHER-ORDER",
            amount=self.order.total_amount,
        )

        self.client.post(
            reverse("payments:jazzcash_callback"),
            self.jazzcash_response(),
        )

        self.order.refresh_from_db()
        self.product.refresh_from_db()
        self.assertEqual(self.order.status, "Pending")
        self.assertEqual(self.product.stock, 7)

    def test_easypaisa_callback_rejects_signed_amount_mismatch(self):
        Transaction.objects.create(
            order=self.order,
            gateway="EasyPaisa",
            txn_ref=self.order.order_reference,
            amount=self.order.total_amount,
        )
        data = {
            "storeId": "",
            "orderRefNum": self.order.order_reference,
            "amount": "49.99",
            "status": "SUCCESS",
        }
        data["merchantHashedReq"] = generate_easypaisa_hash(data)

        self.client.post(reverse("payments:easypaisa_callback"), data)
        self.order.refresh_from_db()
        self.product.refresh_from_db()
        self.assertEqual(self.order.status, "Pending")
        self.assertEqual(self.product.stock, 7)

    def test_successful_payment_with_insufficient_stock_does_not_oversell(self):
        Transaction.objects.create(
            order=self.order,
            gateway="JazzCash",
            txn_ref=self.order.order_reference,
            amount=self.order.total_amount,
        )
        self.product.stock = 1
        self.product.save(update_fields=["stock"])

        self.client.post(
            reverse("payments:jazzcash_callback"),
            self.jazzcash_response(),
        )

        self.order.refresh_from_db()
        self.product.refresh_from_db()
        self.assertEqual(self.order.status, "Failed")
        self.assertEqual(self.product.stock, 1)

