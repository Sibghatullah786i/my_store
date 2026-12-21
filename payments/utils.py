"""
IMPORTANT: JazzCash and EasyPaisa's exact field names occasionally differ
by merchant onboarding type (Hosted Checkout vs API-based). The structure
below follows JazzCash's standard Hosted Checkout (HTTP POST) integration
and EasyPaisa's standard hosted flow. Before going live, cross-check every
field name against the integration guide your merchant portal gives you —
if a field name doesn't match exactly, the hash will be invalid and the
gateway will reject the transaction.
"""

import hashlib
import hmac
from datetime import datetime, timedelta
from django.conf import settings


# =========================================================
# JazzCash
# =========================================================

def build_jazzcash_payload(order):
    """
    Builds the full pp_ parameter dict for JazzCash's hosted checkout,
    including the secure hash. Returns a dict ready to be rendered as
    hidden <input> fields in an auto-submitting form (see
    payments/templates/payments/payment_processing.html).
    """
    now = datetime.now()
    txn_datetime = now.strftime("%Y%m%d%H%M%S")
    expiry_datetime = (now + timedelta(hours=1)).strftime("%Y%m%d%H%M%S")

    # amount must be in paisa (i.e. Rs. 100.00 -> "10000"), no decimal point
    amount_in_paisa = str(int(order.total_amount * 100))

    params = {
        "pp_Version": "1.1",
        "pp_TxnType": "MWALLET",
        "pp_Language": "EN",
        "pp_MerchantID": settings.JAZZCASH_MERCHANT_ID,
        "pp_Password": settings.JAZZCASH_PASSWORD,
        "pp_TxnRefNo": order.order_reference,
        "pp_Amount": amount_in_paisa,
        "pp_TxnCurrency": "PKR",
        "pp_TxnDateTime": txn_datetime,
        "pp_BillReference": order.order_reference,
        "pp_Description": f"Payment for order {order.order_reference}",
        "pp_TxnExpiryDateTime": expiry_datetime,
        "pp_ReturnURL": settings.JAZZCASH_RETURN_URL,
    }

    params["pp_SecureHash"] = generate_jazzcash_hash(params)
    return params


def generate_jazzcash_hash(params):
    """
    JazzCash hash rule: sort all pp_ keys alphabetically, join their
    VALUES (not keys) with "&", prepend the Integrity Salt, then
    HMAC-SHA256 with the Integrity Salt as the key, output as uppercase hex.
    """
    sorted_keys = sorted(k for k in params.keys() if params[k] not in (None, ""))
    joined_values = "&".join(str(params[k]) for k in sorted_keys)
    hash_string = f"{settings.JAZZCASH_INTEGRITY_SALT}&{joined_values}"

    secure_hash = hmac.new(
        settings.JAZZCASH_INTEGRITY_SALT.encode("utf-8"),
        hash_string.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest().upper()

    return secure_hash


def verify_jazzcash_response(response_data):
    """
    Call this in the callback view before trusting pp_ResponseCode.
    Rebuilds the hash from the returned fields (excluding pp_SecureHash
    itself) and compares against what JazzCash sent back.
    """
    received_hash = response_data.get("pp_SecureHash", "")
    check_params = {k: v for k, v in response_data.items() if k != "pp_SecureHash"}
    expected_hash = generate_jazzcash_hash(check_params)
    return hmac.compare_digest(received_hash, expected_hash)


def get_jazzcash_gateway_url():
    return (
        settings.JAZZCASH_LIVE_URL
        if settings.PAYMENT_MODE == "live"
        else settings.JAZZCASH_SANDBOX_URL
    )


# =========================================================
# EasyPaisa
# =========================================================

def build_easypaisa_payload(order):
    """
    Builds the parameter dict for EasyPaisa's hosted checkout page.
    """
    amount_str = f"{order.total_amount:.2f}"

    params = {
        "storeId": settings.EASYPAISA_STORE_ID,
        "orderRefNum": order.order_reference,
        "amount": amount_str,
        "postBackURL": settings.EASYPAISA_RETURN_URL,
        "merchantHashedReq": "",  # filled below
        "autoRedirect": "1",
        "paymentMethod": "MA_PAYMENT_METHOD",  # mobile account; adjust per your onboarding type
    }

    params["merchantHashedReq"] = generate_easypaisa_hash(params)
    return params


def generate_easypaisa_hash(params):
    """
    EasyPaisa hash rule: concatenate storeId + amount + orderRefNum + hashKey
    (order matters — confirm exact concatenation order against your
    merchant integration guide), then SHA-256 hex digest.
    """
    raw_string = (
        f"{params['storeId']}{params['amount']}"
        f"{params['orderRefNum']}{settings.EASYPAISA_HASH_KEY}"
    )
    return hashlib.sha256(raw_string.encode("utf-8")).hexdigest()


def verify_easypaisa_response(response_data):
    """
    Verify EasyPaisa's callback the same way — rebuild the hash from
    the returned fields and compare, never trust status blindly.
    """
    received_hash = response_data.get("merchantHashedReq", "")
    if not all(key in response_data for key in ("storeId", "amount", "orderRefNum")):
        return False
    expected_hash = generate_easypaisa_hash(response_data)
    return hmac.compare_digest(received_hash, expected_hash)


def get_easypaisa_gateway_url():
    return (
        settings.EASYPAISA_LIVE_URL
        if settings.PAYMENT_MODE == "live"
        else settings.EASYPAISA_SANDBOX_URL
    )
