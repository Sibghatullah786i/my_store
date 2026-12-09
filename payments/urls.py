from django.urls import path
from . import views

app_name = "payments"

urlpatterns = [
    path("<int:order_id>/select/", views.payment_select, name="payment_select"),
    path("<int:order_id>/redirect/", views.payment_redirect, name="payment_redirect"),
    path("jazzcash/callback/", views.jazzcash_callback, name="jazzcash_callback"),
    path("easypaisa/callback/", views.easypaisa_callback, name="easypaisa_callback"),
    path("<int:order_id>/failed/", views.payment_failed, name="payment_failed"),
]
