from django.contrib import admin
from .models import Order, OrderItem


class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0
    readonly_fields = ["product", "product_name", "price", "quantity"]


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = ["order_reference", "user", "status", "payment_method", "total_amount", "created_at"]
    list_filter = ["status", "payment_method"]
    search_fields = ["order_reference", "user__username", "phone_number"]
    inlines = [OrderItemInline]
