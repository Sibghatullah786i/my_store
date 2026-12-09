from django.contrib import admin
from .models import Transaction


@admin.register(Transaction)
class TransactionAdmin(admin.ModelAdmin):
    list_display = ["txn_ref", "gateway", "amount", "status", "created_at"]
    list_filter = ["gateway", "status"]
    readonly_fields = ["raw_response"]
