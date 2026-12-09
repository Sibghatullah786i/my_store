from django.db import models
from orders.models import Order


class Transaction(models.Model):
    GATEWAY_CHOICES = [("JazzCash", "JazzCash"), ("EasyPaisa", "EasyPaisa")]
    STATUS_CHOICES = [("Pending", "Pending"), ("Success", "Success"), ("Failed", "Failed")]

    order = models.ForeignKey(Order, related_name="transactions", on_delete=models.CASCADE)
    gateway = models.CharField(max_length=20, choices=GATEWAY_CHOICES)
    txn_ref = models.CharField(max_length=50)  # same as order.order_reference, sent to gateway
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="Pending")

    # raw response stored for debugging/audit — never trust blindly,
    # always verify the hash before marking an order Paid
    raw_response = models.TextField(blank=True)

    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.gateway} - {self.txn_ref} - {self.status}"
