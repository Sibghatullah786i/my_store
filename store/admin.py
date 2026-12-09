from django.contrib import admin
from .models import Category, Product


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ["name", "parent", "is_active"]
    list_filter = ["is_active", "parent"]
    prepopulated_fields = {"slug": ("name",)}
    search_fields = ["name"]


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ["name", "category", "price", "discount_percent", "stock", "is_active", "is_featured"]
    list_filter = ["category", "is_active", "is_featured"]
    list_editable = ["price", "discount_percent", "stock", "is_active", "is_featured"]
    prepopulated_fields = {"slug": ("name",)}
    search_fields = ["name", "sku"]
