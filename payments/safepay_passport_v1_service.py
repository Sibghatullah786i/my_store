import logging
from decimal import Decimal, InvalidOperation
from urllib.parse import urlencode
from uuid import UUID

from django.conf import settings

from .safepay_service import (
    API_BASE_URLS,
    CHECKOUT_BASE_URLS,
    SafepayError,
    _post_json,
)


logger = logging.getLogger("payments.safepay_service")


def _validate_sandbox_credentials():
    public_key = settings.SAFEPAY_SANDBOX_PUBLIC_KEY
    secret_key = settings.SAFEPAY_SANDBOX_SECRET_KEY
    if not public_key or not secret_key:
        raise SafepayError(
            "Dedicated Safepay sandbox Public and Secret keys are required "
            "for Sandbox checkout."
        )
    if not settings.SAFEPAY_WEBHOOK_SECRET:
        raise SafepayError(
            "Safepay webhook shared secret is required for Sandbox checkout."
        )

    prefix, separator, key_part = public_key.partition("_")
    try:
        valid_public_key = (
            prefix == "sec"
            and bool(separator)
            and str(UUID(key_part)) == key_part.lower()
        )
    except ValueError:
        valid_public_key = False
    if not valid_public_key:
        raise SafepayError(
            "SAFEPAY_SANDBOX_PUBLIC_KEY must be the full Safepay Public key "
            "in sec_<UUID> format."
        )


def create_passport_v1_checkout(order, success_url, cancel_url):
    if settings.SAFEPAY_ENV != "sandbox":
        raise SafepayError(
            "Passport v1 checkout is available only in Safepay sandbox mode."
        )

    _validate_sandbox_credentials()

    try:
        amount = Decimal(str(order.total_amount))
        minor_amount = amount * 100
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise SafepayError("Order amount is invalid for Safepay.") from exc
    if (
        not amount.is_finite()
        or amount <= 0
        or minor_amount != minor_amount.to_integral_value()
    ):
        raise SafepayError("Order amount is invalid for Safepay.")

    api_base_url = API_BASE_URLS["sandbox"]
    tracker_response = _post_json(
        f"{api_base_url}/order/payments/v3/",
        {
            "merchant_api_key": settings.SAFEPAY_SANDBOX_PUBLIC_KEY,
            "intent": "CYBERSOURCE",
            "mode": "payment",
            "currency": "PKR",
            "amount": int(minor_amount),
            "metadata": {
                "source": "hosted",
                "order_id": order.order_reference,
            },
        },
        {"X-SFPY-MERCHANT-SECRET": settings.SAFEPAY_SANDBOX_SECRET_KEY},
        "Sandbox Passport v1 tracker",
    )
    tracker_data = (
        tracker_response.get("data")
        if isinstance(tracker_response, dict)
        else None
    )
    tracker = (
        tracker_data.get("tracker") if isinstance(tracker_data, dict) else None
    )
    tracker_token = tracker.get("token") if isinstance(tracker, dict) else None
    tracker_present = isinstance(tracker_token, str) and bool(tracker_token)
    logger.info(
        "Safepay Sandbox Passport v1 tracker validated: tracker_present=%s",
        tracker_present,
    )
    if not tracker_present:
        raise SafepayError("Safepay response did not contain a payment tracker.")

    passport_response = _post_json(
        f"{api_base_url}/client/passport/v1/token",
        {},
        {"X-SFPY-MERCHANT-SECRET": settings.SAFEPAY_SANDBOX_SECRET_KEY},
        "Sandbox Passport v1 authentication",
        extra_sensitive_values=(tracker_token,),
    )
    passport = (
        passport_response.get("data")
        if isinstance(passport_response, dict)
        else None
    )
    passport_present = isinstance(passport, str) and bool(passport)
    logger.info(
        "Safepay Sandbox Passport v1 response validated: token_present=%s",
        passport_present,
    )
    if not passport_present:
        raise SafepayError(
            "Safepay response did not contain a Passport v1 token."
        )

    checkout_params = {
        "cancel_url": cancel_url,
        "environment": "sandbox",
        "redirect_url": success_url,
        "source": "hosted",
        "tbt": passport,
        "tracker": tracker_token,
    }
    checkout_url = (
        f"{CHECKOUT_BASE_URLS['sandbox']}?{urlencode(checkout_params)}"
    )
    logger.info(
        "Safepay Sandbox Passport v1 checkout prepared: "
        "host=%s query_fields=%s tracker_present=%s passport_present=%s",
        CHECKOUT_BASE_URLS["sandbox"].split("/")[2],
        ",".join(checkout_params),
        bool(checkout_params["tracker"]),
        bool(checkout_params["tbt"]),
    )
    return checkout_url, tracker_token
