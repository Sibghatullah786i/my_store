import hashlib
import hmac
import json
import logging
import re
from decimal import Decimal, InvalidOperation
from urllib.parse import urlencode
from uuid import UUID

import requests
from django.conf import settings


logger = logging.getLogger(__name__)

API_BASE_URLS = {
    "sandbox": "https://sandbox.api.getsafepay.com",
    "production": "https://api.getsafepay.com",
}
CHECKOUT_BASE_URLS = {
    "sandbox": "https://sandbox.api.getsafepay.com/embedded/",
    "production": "https://getsafepay.com/embedded/",
}

SENSITIVE_RESPONSE_KEYS = re.compile(
    r"(?:api.?key|secret|token|passport|authorization|checkout.?secret|"
    r"card|cvv|pan|customer|email|phone|address|name|amount|currency|"
    r"order.?id|tracker|payment.?method)",
    re.IGNORECASE,
)


class SafepayError(Exception):
    pass


def _redact_text(value, sensitive_values=()):
    for credential in (
        settings.SAFEPAY_PUBLIC_KEY,
        settings.SAFEPAY_SECRET_KEY,
        settings.SAFEPAY_WEBHOOK_SECRET,
        *sensitive_values,
    ):
        if credential:
            value = value.replace(credential, "[REDACTED]")

    value = re.sub(
        r"\b(?:sec|cks|track|evt|cus|cap|req|auth)_[A-Za-z0-9._~-]+\b",
        "[REDACTED]",
        value,
        flags=re.IGNORECASE,
    )
    value = re.sub(
        r"\bBearer\s+\S+",
        "Bearer [REDACTED]",
        value,
        flags=re.IGNORECASE,
    )
    value = re.sub(
        r"(?i)(api[_-]?key|secret|authorization|token|passport|"
        r"checkout[_-]?secret)(\s*[\"']?\s*[:=]\s*[\"']?)[^\"'\s,}<]+",
        r"\1\2[REDACTED]",
        value,
    )
    value = re.sub(
        r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b",
        "[REDACTED]",
        value,
        flags=re.IGNORECASE,
    )
    value = re.sub(r"(?<!\d)(?:\d[ -]?){13,19}(?!\d)", "[REDACTED]", value)
    value = re.sub(
        r"(?<!\w)\+?\d[\d ()-]{7,}\d(?!\w)",
        "[REDACTED]",
        value,
    )
    return value


def _sensitive_request_values(value):
    if isinstance(value, dict):
        for key, item in value.items():
            if SENSITIVE_RESPONSE_KEYS.search(str(key)):
                if isinstance(item, str):
                    yield item
                elif isinstance(item, (int, float)):
                    yield str(item)
            else:
                yield from _sensitive_request_values(item)
    elif isinstance(value, list):
        for item in value:
            yield from _sensitive_request_values(item)


def _response_error_details(response, sensitive_values):
    try:
        body = response.json()
    except ValueError:
        return "upstream_error", "Safepay returned a non-JSON error response."

    if not isinstance(body, dict):
        return "upstream_error", "Safepay returned an invalid error response."

    status = body.get("status")
    error = body.get("error")
    nested_error = error if isinstance(error, dict) else {}
    status_data = status if isinstance(status, dict) else {}
    code = (
        body.get("code")
        or nested_error.get("code")
        or status_data.get("code")
        or "upstream_error"
    )
    messages = [
        body.get("message"),
        nested_error.get("message"),
        error if isinstance(error, str) else None,
    ]
    errors = status_data.get("errors")
    if isinstance(errors, list):
        messages.extend(errors[:3])
    elif isinstance(errors, str):
        messages.append(errors)

    message = "; ".join(
        _redact_text(str(item), sensitive_values)
        for item in messages
        if isinstance(item, str) and item.strip()
    )
    if not message:
        message = "Safepay rejected the request."

    return (
        _redact_text(str(code), sensitive_values)[:100],
        re.sub(r"[\r\n\t]+", " ", message)[:500],
    )


def _response_json(response, operation):
    try:
        return response.json()
    except ValueError as exc:
        raise SafepayError(
            f"Safepay returned an invalid {operation} response."
        ) from exc


def _validate_configuration():
    if settings.SAFEPAY_ENV not in API_BASE_URLS:
        raise SafepayError("SAFEPAY_ENV must be 'sandbox' or 'production'.")
    if not all(
        (
            settings.SAFEPAY_PUBLIC_KEY,
            settings.SAFEPAY_SECRET_KEY,
            settings.SAFEPAY_WEBHOOK_SECRET,
        )
    ):
        raise SafepayError(
            "Safepay public, secret, and webhook credentials are required."
        )

    prefix, separator, key_part = settings.SAFEPAY_PUBLIC_KEY.partition("_")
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
            "SAFEPAY_PUBLIC_KEY must be the full Safepay Public key "
            "in sec_<UUID> format."
        )


def _post_json(url, payload, headers, operation, extra_sensitive_values=()):
    sensitive_values = [*headers.values(), *extra_sensitive_values]
    sensitive_values.extend(_sensitive_request_values(payload))
    try:
        response = requests.post(
            url,
            json=payload,
            headers=headers,
            timeout=(3, 10),
        )
    except requests.RequestException as exc:
        logger.error(
            "Safepay %s request failed: code=transport_error message=%s",
            operation,
            _redact_text(str(exc), sensitive_values)[:500],
        )
        raise SafepayError(f"Safepay {operation} request failed.") from exc

    if not response.ok:
        error_code, error_message = _response_error_details(
            response, sensitive_values
        )
        logger.error(
            "Safepay %s request failed: HTTP %s code=%s message=%s",
            operation,
            response.status_code,
            error_code,
            error_message,
        )
        raise SafepayError(
            f"Safepay {operation} request failed with HTTP {response.status_code}."
        )

    logger.info(
        "Safepay %s request succeeded: HTTP %s",
        operation,
        response.status_code,
    )
    return _response_json(response, operation)


def create_checkout_session(order, success_url, cancel_url):
    _validate_configuration()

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

    api_base_url = API_BASE_URLS[settings.SAFEPAY_ENV]
    tracker_url = f"{api_base_url}/order/payments/v3/"
    tracker_payload = {
        "merchant_api_key": settings.SAFEPAY_PUBLIC_KEY,
        "intent": "CYBERSOURCE",
        "mode": "payment",
        "currency": "PKR",
        "amount": int(minor_amount),
        "metadata": {
            "source": "hosted",
            "order_id": order.order_reference,
        },
    }
    tracker_response = _post_json(
        tracker_url,
        tracker_payload,
        {"X-SFPY-MERCHANT-SECRET": settings.SAFEPAY_SECRET_KEY},
        "payment tracker",
    )
    tracker_data = (
        tracker_response.get("data")
        if isinstance(tracker_response, dict)
        else None
    )
    tracker = tracker_data.get("tracker") if isinstance(tracker_data, dict) else None
    tracker_token = tracker.get("token") if isinstance(tracker, dict) else None
    checkout_secret = (
        tracker.get("checkout_secret") if isinstance(tracker, dict) else None
    )
    tracker_present = isinstance(tracker_token, str) and bool(tracker_token)
    checkout_secret_present = (
        isinstance(checkout_secret, str) and bool(checkout_secret)
    )
    logger.info(
        "Safepay tracker response validated: tracker_present=%s "
        "checkout_secret_present=%s",
        tracker_present,
        checkout_secret_present,
    )
    if not tracker_present:
        raise SafepayError("Safepay response did not contain a payment tracker.")
    if not checkout_secret_present:
        raise SafepayError(
            "Safepay tracker response did not contain checkout credentials."
        )

    passport_url = f"{api_base_url}/order/passport/v2/token"
    passport_response = _post_json(
        passport_url,
        {"tracker": tracker_token, "purpose": "checkout"},
        {"X-SFPY-CHECKOUT-SECRET": checkout_secret},
        "checkout authentication",
    )
    passport_data = (
        passport_response.get("data")
        if isinstance(passport_response, dict)
        else None
    )
    passport = passport_data.get("token") if isinstance(passport_data, dict) else None
    passport_present = isinstance(passport, str) and bool(passport)
    passport_tracker_matches = (
        isinstance(passport_data, dict)
        and passport_data.get("tracker") == tracker_token
    )
    logger.info(
        "Safepay Passport response validated: token_present=%s "
        "tracker_matches=%s",
        passport_present,
        passport_tracker_matches,
    )
    if not passport_present:
        raise SafepayError("Safepay response did not contain a checkout token.")
    if not passport_tracker_matches:
        raise SafepayError("Safepay checkout token did not match its tracker.")

    checkout_params = {
        "cancel_url": cancel_url,
        "environment": settings.SAFEPAY_ENV,
        "redirect_url": success_url,
        "source": "hosted",
        "tbt": passport,
        "tracker": tracker_token,
    }
    checkout_url = (
        f"{CHECKOUT_BASE_URLS[settings.SAFEPAY_ENV]}?{urlencode(checkout_params)}"
    )
    logger.info(
        "Safepay hosted checkout URL prepared: environment=%s host=%s "
        "query_fields=%s tracker_matches=%s passport_present=%s",
        settings.SAFEPAY_ENV,
        CHECKOUT_BASE_URLS[settings.SAFEPAY_ENV].split("/")[2],
        ",".join(checkout_params),
        checkout_params["tracker"] == tracker_token,
        checkout_params["tbt"] == passport,
    )
    return checkout_url, tracker_token


def verify_success_signature(tracker, signature):
    if not tracker or not signature or not settings.SAFEPAY_SECRET_KEY:
        return False
    expected = hmac.new(
        settings.SAFEPAY_SECRET_KEY.encode("utf-8"),
        tracker.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(expected, signature)


def verify_webhook(raw_body, signature):
    if not raw_body or not signature or not settings.SAFEPAY_WEBHOOK_SECRET:
        return None

    try:
        envelope = json.loads(raw_body)
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None

    data = envelope.get("data") if isinstance(envelope, dict) else None
    if not isinstance(data, dict):
        return None

    signed_payload = json.dumps(
        envelope, ensure_ascii=False, separators=(",", ":")
    )
    expected = hmac.new(
        settings.SAFEPAY_WEBHOOK_SECRET.encode("utf-8"),
        signed_payload.encode("utf-8"),
        hashlib.sha512,
    ).hexdigest()
    if not hmac.compare_digest(expected, signature):
        return None
    return envelope
