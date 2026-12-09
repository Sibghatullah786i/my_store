from django.urls import path
from . import views

app_name = "orders"

urlpatterns = [
    path("checkout/", views.checkout_view, name="checkout"),
    path("<int:order_id>/success/", views.order_success, name="order_success"),
    path("<int:order_id>/", views.order_detail, name="order_detail"),
    path("<int:order_id>/status/", views.order_status_json, name="order_status"),
]
