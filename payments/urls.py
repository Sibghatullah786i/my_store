from django.urls import path
from . import views

app_name = "payments"

urlpatterns = [
    path("<int:order_id>/select/", views.payment_select, name="payment_select"),
    path(
        "api/<int:order_id>/safepay/session/",
        views.SafepayCheckoutSessionView.as_view(),
        name="checkout_session",
    ),
    path(
        "safepay/return/<int:order_id>/",
        views.safepay_return,
        name="safepay_return",
    ),
    path(
        "safepay/cancel/<int:order_id>/",
        views.safepay_cancel,
        name="safepay_cancel",
    ),
    path("safepay/webhook/", views.safepay_webhook, name="safepay_webhook"),
    path("<int:order_id>/failed/", views.payment_failed, name="payment_failed"),
]
