# SuperStore — Complete Ready-to-Run Django Project

This is a COMPLETE Django project, including manage.py and the settings
package. Nothing needs to be merged or copied — just install dependencies
and run migrations.

## This was tested end-to-end before delivery
- makemigrations / migrate: all 5 custom apps confirmed working
- Homepage, category page, login, register, admin: all return real
  rendered HTML (verified with automated requests, not just "should work")

## Setup (5 commands)

```
python -m venv venv
venv\Scripts\activate          (Windows)   or   source venv/bin/activate   (Mac/Linux)
pip install -r requirements.txt
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

Then visit:
- http://127.0.0.1:8000/admin/ — log in, add Categories (Grocery, Cosmetics)
  and a few Products under each
- http://127.0.0.1:8000/ — your storefront

## Local environment configuration

No `.env` file or Django secret key is included in Git. Copy
`.env.example` to `.env` (ignored by Git), generate a new `SECRET_KEY`, and
fill in only the credentials for services you use. Generate a key with:

```
python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
```

Set the returned value as `SECRET_KEY` in `.env`. Use sandbox merchant
credentials for payment testing. If a secret was ever committed to Git,
rotate it; removing it from the latest revision does not remove it from
repository history.

## Known placeholders to swap before demoing
- `static/images/banners/*.jpg`, `static/images/categories/*.jpg` —
  generated placeholder graphics, not real photography
- No products are seeded — add them via `/admin/` after creating your
  superuser

## App overview
| App | Responsibility |
|---|---|
| `accounts` | Register, login, logout, profile, order history |
| `store` | Category (with subcategories), Product, home/category/detail/search |
| `cart` | Session-linked-to-user cart, AJAX add/update/remove |
| `orders` | Checkout, Order + OrderItem, order status polling |
| `payments` | Safepay hosted card sessions and signed webhooks |

### Safepay sandbox checkout

When `SAFEPAY_ENV=sandbox`, normal checkout creates a tracker with
`POST /order/payments/v3/` using the dedicated Sandbox Public key as
`merchant_api_key` and the Sandbox Secret key in `X-SFPY-MERCHANT-SECRET`.
It requests the Hosted Checkout Passport v1 token from
`POST /client/passport/v1/token` and redirects to the Sandbox `/embedded/`
checkout. This matches Safepay's
[Express Checkout guide](https://safepay-docs.netlify.app/build-your-integration/express-checkout?platform=web)
and the official [Node core SDK](https://github.com/getsafepay/node-core)
Passport v1 and checkout URL implementation. This Sandbox route is used
because the merchant's v1 Hosted Checkout completed successfully while the
v2 Passport was rejected by Hosted Checkout.

When `SAFEPAY_ENV=production`, the existing tracker-scoped Passport v2 flow
and production credentials remain in use. The v2 service implementation is
preserved; this change does not switch production payments to Passport v1.
The order total is sent in PKR paisa. Card details are collected by Safepay,
not this app.

Configure the dedicated Sandbox credentials using the exact Public key
(including its `sec_` prefix) and Secret key from Safepay Sandbox Developers.
The Public key suffix must be UUID-formatted; do not use a bare UUID or the
Secret key as `merchant_api_key`. There is no fallback from missing Sandbox
credentials to production credentials.

The webhook endpoint is
`https://<your-public-host>/payments/safepay/webhook/`. It verifies the
`X-SFPY-SIGNATURE` HMAC-SHA512 over the exact raw request body bytes using
`SAFEPAY_WEBHOOK_SECRET`; JSON whitespace, property order, and formatting are
not changed before signature verification. A signed `TRACKER_ENDED` event must
also match the `payment.succeeded` type, stored tracker, order reference, PKR
amount, and pending transaction before the locked order/stock finalizer can
fulfill it.
Legacy signed `payment:created` notifications remain supported for existing
pending transactions. Browser returns and cancel redirects never mark an
order paid or cancelled.
Safepay request logs include upstream HTTP statuses and boolean checks for
tracker/token presence; the Passport v2 flow also checks that its returned
tracker matches. Upstream errors log sanitized provider codes/messages.
Credentials, tracker/Passport tokens, and full checkout URLs or response
bodies are not logged.

Set the following in a private `.env` file using credentials from the
Safepay merchant dashboard:

```
SAFEPAY_ENV=sandbox
# Production Passport v2 credentials (not used for Sandbox checkout).
SAFEPAY_PUBLIC_KEY=
SAFEPAY_SECRET_KEY=
# Separate webhook shared secret from Developers > Endpoints.
SAFEPAY_WEBHOOK_SECRET=
# Normal Sandbox Hosted Checkout credentials.
SAFEPAY_SANDBOX_PUBLIC_KEY=
SAFEPAY_SANDBOX_SECRET_KEY=
```

Configure Safepay to send card payment webhooks to
`https://<your-public-host>/payments/safepay/webhook/` in the Safepay
dashboard and copy the endpoint's shared secret to `SAFEPAY_WEBHOOK_SECRET`.
Do not copy Raastwire settings or secrets into this card integration. No
card numbers or CVV are handled by this app.
For existing `.env` files, `SAFEPAY_API_KEY` and `SAFEPAY_V1_SECRET` remain
accepted as backward-compatible aliases for the Public and Secret keys.

Apply the included payments migration to update transaction gateway and
status choices. Existing orders and transaction records are preserved.

To exercise a successful sandbox payment, use the test card values provided
by Safepay for your merchant account, complete hosted checkout, and confirm
the signed `payment.succeeded` webhook reaches the configured endpoint. The
webhook—not the browser return—marks the order paid. Safepay's documented
failed event example does not include the order reference, amount, or currency
needed to safely update this order, so failed/non-success events leave it
pending. No test card values are included here.

### Storefront login session lifetime

Successful storefront login and registration start a fresh authenticated
session with a fixed 10-minute deadline. Ordinary requests do not move that
deadline; after it passes, the next request logs the user out and returns them
to the login page with an expiration message. This applies to storefront
customer sessions. Staff accounts and Django admin sessions are not subject
to this storefront timeout. Existing non-staff storefront sessions without a
recorded deadline receive a 10-minute deadline on their first request after
this update. No database migration is needed.

Session data uses Django's database session backend. Session cookies are
HTTP-only and SameSite=Lax; session and CSRF cookies use Secure when `DEBUG`
is false, allowing local HTTP development without weakening production
configuration.

`DEBUG` defaults to false. Set `DEBUG=True` only for local development (the
provided `.env.example` does this); production must set `DEBUG=False`, a
production `ALLOWED_HOSTS` list, and serve the site over HTTPS. With debugging
disabled, Django redirects HTTP requests to HTTPS and enables one-year HSTS
including subdomains.
