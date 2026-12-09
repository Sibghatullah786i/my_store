from django.db import models
from django.contrib.auth.models import User
from django.utils.crypto import get_random_string
from store.models import Product


class Order(models.Model):
    STATUS_CHOICES = [
        ("Pending", "Pending"),
        ("Paid", "Paid"),
        ("Failed", "Failed"),
        ("Cancelled", "Cancelled"),
        ("Shipped", "Shipped"),
        ("Delivered", "Delivered"),
    ]

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="orders")
    order_reference = models.CharField(max_length=30, unique=True, blank=True)

    # shipping details (kept simple / inline rather than a separate model
    # so checkout is a single form submit)
    full_name = models.CharField(max_length=150)
    phone_number = models.CharField(max_length=20)
    address_line = models.CharField(max_length=255)
    city = models.CharField(max_length=100)

    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="Pending")
    payment_method = models.CharField(max_length=20, blank=True)  # "JazzCash" / "EasyPaisa"

    total_amount = models.DecimalField(max_digits=10, decimal_places=2)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.order_reference

    def save(self, *args, **kwargs):
        if not self.order_reference:
            # e.g. ORD-8F3K2Q1A — used as the txn reference sent to
            # JazzCash/EasyPaisa, must be unique per transaction
            self.order_reference = "ORD-" + get_random_string(
                10, allowed_chars="ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
            )
        super().save(*args, **kwargs)


class OrderItem(models.Model):
    order = models.ForeignKey(Order, related_name="items", on_delete=models.CASCADE)
    product = models.ForeignKey(Product, on_delete=models.SET_NULL, null=True)
    product_name = models.CharField(max_length=200)  # snapshot, survives product deletion
    price = models.DecimalField(max_digits=10, decimal_places=2)  # price at time of purchase
    quantity = models.PositiveIntegerField(default=1)

    def __str__(self):
        return f"{self.quantity} x {self.product_name}"

    @property
    def subtotal(self):
        return round(self.price * self.quantity, 2)
