import hashlib
import hmac
import json
import re
from decimal import Decimal
from urllib.parse import parse_qs, urlparse

from django.contrib.auth.models import User
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from cart.models import Cart, CartItem
from orders.models import Order, OrderItem
from store.models import Category, Product

from .models import Transaction
from .safepay_service import verify_success_signature, verify_webhook


SAFEPAY_TEST_SETTINGS = {
    "SAFEPAY_ENV": "sandbox",
    "SAFEPAY_PUBLIC_KEY": "sec_11111111-1111-4111-8111-111111111111",
    "SAFEPAY_SECRET_KEY": "test-secret-key",
    "SAFEPAY_WEBHOOK_SECRET": "test-webhook-secret",
    "SAFEPAY_SANDBOX_PUBLIC_KEY": "sec_22222222-2222-4222-8222-222222222222",
    "SAFEPAY_SANDBOX_SECRET_KEY": "test-sandbox-secret-key",
}


class SafepayPaymentTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="customer", password="pass12345")
        self.category = Category.objects.create(name="Groceries")
        self.product = Product.objects.create(
            category=self.category,
            name="Rice",
            price=Decimal("25.00"),
            stock=7,
        )
        self.order = Order.objects.create(
            user=self.user,
            full_name="Customer",
            phone_number="03001234567",
            address_line="1 Main Street",
            city="Lahore",
            status="Pending",
            total_amount=Decimal("50.00"),
        )
        OrderItem.objects.create(
            order=self.order,
            product=self.product,
            product_name=self.product.name,
            price=Decimal("25.00"),
            quantity=2,
        )
        self.cart = Cart.objects.create(user=self.user)
        CartItem.objects.create(cart=self.cart, product=self.product, quantity=2)

    def add_safepay_transaction(self, tracker=None):
        return Transaction.objects.create(
            order=self.order,
            gateway="Safepay",
            txn_ref=tracker or self.order.order_reference,
            amount=self.order.total_amount,
            status="Pending",
        )

    def webhook_payload(self, state="PAID", amount="50.00", currency="PKR"):
        return {
            "data": {
                "client_id": "test-client",
                "notification": {
                    "amount": amount,
                    "currency": currency,
                    "metadata": {"order_id": self.order.order_reference},
                    "state": state,
                    "tracker": "tracker-test",
                },
                "token": "webhook-token",
                "type": "payment:created",
            }
        }

    def v3_webhook_payload(
        self, tracker="track-test", amount=5000, currency="PKR", state="TRACKER_ENDED"
    ):
        return {
            "type": "payment.succeeded",
            "data": {
                "amount": amount,
                "currency": currency,
                "intent": "CYBERSOURCE",
                "metadata": {
                    "order_id": self.order.order_reference,
                    "source": "hosted",
                },
                "state": state,
                "tracker": tracker,
            },
        }

    def signed_webhook(self, payload):
        raw_body = json.dumps(
            payload, ensure_ascii=False, separators=(",", ":")
        ).encode("utf-8")
        signature = hmac.new(
            SAFEPAY_TEST_SETTINGS["SAFEPAY_WEBHOOK_SECRET"].encode("utf-8"),
            raw_body,
            hashlib.sha512,
        ).hexdigest()
        return raw_body, signature

    def post_webhook(self, payload, signature=None):
        raw_body, expected_signature = self.signed_webhook(payload)
        return self.client.post(
            reverse("payments:safepay_webhook"),
            raw_body,
            content_type="application/json",
            HTTP_X_SFPY_SIGNATURE=signature or expected_signature,
        )

    @override_settings(**SAFEPAY_TEST_SETTINGS)
    def test_creates_sandbox_session_and_checkout_url(self):
        from unittest.mock import Mock, patch

        self.client.force_login(self.user)
        tracker_response = Mock()
        tracker_response.ok = True
        tracker_response.status_code = 201
        tracker_response.json.return_value = {
            "data": {
                "tracker": {
                    "token": "track-sandbox",
                }
            }
        }
        passport_response = Mock()
        passport_response.ok = True
        passport_response.status_code = 200
        passport_response.json.return_value = {"data": "sandbox-passport"}
        with patch(
            "payments.safepay_service.requests.post",
            side_effect=[tracker_response, passport_response],
        ) as post:
            response = self.client.post(
                reverse("payments:checkout_session", args=[self.order.id])
            )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(
            post.call_args_list[0].args[0],
            "https://sandbox.api.getsafepay.com/order/payments/v3/",
        )
        self.assertEqual(
            post.call_args_list[0].kwargs["json"],
            {
                "amount": 5000,
                "currency": "PKR",
                "intent": "CYBERSOURCE",
                "merchant_api_key": (
                    "sec_22222222-2222-4222-8222-222222222222"
                ),
                "metadata": {
                    "order_id": self.order.order_reference,
                    "source": "hosted",
                },
                "mode": "payment",
            },
        )
        self.assertEqual(
            post.call_args_list[0].kwargs["headers"],
            {"X-SFPY-MERCHANT-SECRET": "test-sandbox-secret-key"},
        )
        self.assertEqual(
            post.call_args_list[1].args[0],
            "https://sandbox.api.getsafepay.com/client/passport/v1/token",
        )
        self.assertEqual(post.call_args_list[1].kwargs["json"], {})
        self.assertEqual(
            post.call_args_list[1].kwargs["headers"],
            {"X-SFPY-MERCHANT-SECRET": "test-sandbox-secret-key"},
        )
        checkout_url = response.json()["checkout_url"]
        self.assertEqual(
            urlparse(checkout_url).geturl().split("?")[0],
            "https://sandbox.api.getsafepay.com/embedded/",
        )
        self.assertEqual(
            parse_qs(urlparse(checkout_url).query),
            {
                "cancel_url": [
                    f"http://testserver{reverse('payments:safepay_cancel', args=[self.order.id])}"
                ],
                "environment": ["sandbox"],
                "redirect_url": [
                    f"http://testserver{reverse('payments:safepay_return', args=[self.order.id])}"
                ],
                "source": ["hosted"],
                "tbt": ["sandbox-passport"],
                "tracker": ["track-sandbox"],
            },
        )
        transaction = self.order.transactions.get()
        self.assertEqual(transaction.gateway, "Safepay")
        self.assertEqual(transaction.txn_ref, "track-sandbox")

    @override_settings(**SAFEPAY_TEST_SETTINGS)
    def test_sandbox_session_and_signed_webhook_fulfill_once(self):
        from unittest.mock import Mock, patch

        self.client.force_login(self.user)
        tracker_response = Mock()
        tracker_response.ok = True
        tracker_response.status_code = 201
        tracker_response.json.return_value = {
            "data": {"tracker": {"token": "track-sandbox-lifecycle"}}
        }
        passport_response = Mock()
        passport_response.ok = True
        passport_response.status_code = 200
        passport_response.json.return_value = {"data": "sandbox-passport"}
        with patch(
            "payments.safepay_service.requests.post",
            side_effect=[tracker_response, passport_response],
        ):
            session_response = self.client.post(
                reverse("payments:checkout_session", args=[self.order.id])
            )

        self.assertEqual(session_response.status_code, 201)
        txn = self.order.transactions.get()
        self.assertEqual(txn.txn_ref, "track-sandbox-lifecycle")
        self.assertEqual(txn.status, "Pending")

        payload = self.v3_webhook_payload(tracker="track-sandbox-lifecycle")
        response = self.post_webhook(payload)
        self.assertEqual(response.status_code, 200)
        self.order.refresh_from_db()
        txn.refresh_from_db()
        self.product.refresh_from_db()
        self.assertEqual(self.order.status, "Paid")
        self.assertEqual(txn.status, "Success")
        self.assertEqual(self.product.stock, 5)

        duplicate = self.post_webhook(payload)
        self.assertEqual(duplicate.status_code, 200)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, "Paid")
        self.assertEqual(self.order.transactions.get().status, "Success")
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 5)

    @override_settings(**SAFEPAY_TEST_SETTINGS)
    def test_sandbox_session_requires_dedicated_sandbox_credentials(self):
        from unittest.mock import patch

        self.client.force_login(self.user)
        with (
            override_settings(
                SAFEPAY_SANDBOX_PUBLIC_KEY="",
                SAFEPAY_SANDBOX_SECRET_KEY="",
            ),
            patch("payments.safepay_service.requests.post") as post,
        ):
            response = self.client.post(
                reverse("payments:checkout_session", args=[self.order.id])
            )

        self.assertEqual(response.status_code, 502)
        self.assertIn("Dedicated Safepay sandbox", response.json()["detail"])
        post.assert_not_called()
        self.assertFalse(self.order.transactions.exists())
        self.order.refresh_from_db()
        self.assertEqual(self.order.payment_method, "")

    @override_settings(**SAFEPAY_TEST_SETTINGS)
    def test_sandbox_session_requires_webhook_secret_before_creating_tracker(self):
        from unittest.mock import patch

        self.client.force_login(self.user)
        with (
            override_settings(SAFEPAY_WEBHOOK_SECRET=""),
            patch("payments.safepay_service.requests.post") as post,
        ):
            response = self.client.post(
                reverse("payments:checkout_session", args=[self.order.id])
            )

        self.assertEqual(response.status_code, 502)
        self.assertIn("webhook shared secret is required", response.json()["detail"])
        post.assert_not_called()
        self.assertFalse(self.order.transactions.exists())

    @override_settings(**SAFEPAY_TEST_SETTINGS)
    def test_production_checkout_keeps_passport_v2_flow(self):
        from unittest.mock import Mock, patch

        self.client.force_login(self.user)
        tracker_response = Mock()
        tracker_response.ok = True
        tracker_response.status_code = 201
        tracker_response.json.return_value = {
            "data": {
                "tracker": {
                    "token": "track-production",
                    "checkout_secret": "production-checkout-secret",
                }
            }
        }
        passport_response = Mock()
        passport_response.ok = True
        passport_response.status_code = 200
        passport_response.json.return_value = {
            "data": {
                "token": "production-passport",
                "token_type": "Bearer",
                "purpose": "checkout",
                "tracker": "track-production",
            }
        }

        with (
            override_settings(SAFEPAY_ENV="production"),
            patch(
                "payments.safepay_service.requests.post",
                side_effect=[tracker_response, passport_response],
            ) as post,
        ):
            response = self.client.post(
                reverse("payments:checkout_session", args=[self.order.id])
            )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(post.call_count, 2)
        self.assertEqual(
            post.call_args_list[0].args[0],
            "https://api.getsafepay.com/order/payments/v3/",
        )
        self.assertEqual(
            post.call_args_list[0].kwargs["json"]["merchant_api_key"],
            SAFEPAY_TEST_SETTINGS["SAFEPAY_PUBLIC_KEY"],
        )
        self.assertEqual(
            post.call_args_list[0].kwargs["headers"],
            {"X-SFPY-MERCHANT-SECRET": SAFEPAY_TEST_SETTINGS["SAFEPAY_SECRET_KEY"]},
        )
        self.assertEqual(
            post.call_args_list[1].args[0],
            "https://api.getsafepay.com/order/passport/v2/token",
        )
        self.assertEqual(
            post.call_args_list[1].kwargs["json"],
            {"tracker": "track-production", "purpose": "checkout"},
        )
        self.assertEqual(
            post.call_args_list[1].kwargs["headers"],
            {"X-SFPY-CHECKOUT-SECRET": "production-checkout-secret"},
        )
        checkout_url = response.json()["checkout_url"]
        parsed_url = urlparse(checkout_url)
        self.assertEqual(
            f"{parsed_url.scheme}://{parsed_url.netloc}{parsed_url.path}",
            "https://getsafepay.com/embedded/",
        )
        self.assertEqual(parse_qs(urlparse(checkout_url).query)["environment"], ["production"])
        self.assertEqual(
            parse_qs(urlparse(checkout_url).query)["tbt"], ["production-passport"]
        )
        self.assertEqual(
            self.order.transactions.get().txn_ref, "track-production"
        )

    @override_settings(**SAFEPAY_TEST_SETTINGS)
    def test_session_logs_upstream_status_and_safe_checkout_validation(self):
        from unittest.mock import Mock, patch

        self.client.force_login(self.user)
        tracker_response = Mock()
        tracker_response.ok = True
        tracker_response.status_code = 201
        tracker_response.json.return_value = {
            "data": {"tracker": {"token": "track-diagnostic"}}
        }
        passport_response = Mock()
        passport_response.ok = True
        passport_response.status_code = 201
        passport_response.json.return_value = {"data": "passport-diagnostic"}

        with (
            patch(
                "payments.safepay_service.requests.post",
                side_effect=[tracker_response, passport_response],
            ),
            self.assertLogs("payments.safepay_service", level="INFO") as logs,
        ):
            response = self.client.post(
                reverse("payments:checkout_session", args=[self.order.id])
            )

        self.assertEqual(response.status_code, 201)
        diagnostic_output = "\n".join(logs.output)
        self.assertIn(
            "Sandbox Passport v1 tracker request succeeded: HTTP 201",
            diagnostic_output,
        )
        self.assertIn(
            "Sandbox Passport v1 authentication request succeeded: HTTP 201",
            diagnostic_output,
        )
        self.assertIn("tracker_present=True", diagnostic_output)
        self.assertIn("token_present=True", diagnostic_output)
        self.assertIn(
            "query_fields=cancel_url,environment,redirect_url,source,tbt,tracker",
            diagnostic_output,
        )
        self.assertIn("host=sandbox.api.getsafepay.com", diagnostic_output)
        self.assertNotIn("track-diagnostic", diagnostic_output)
        self.assertNotIn("checkout_secret", diagnostic_output)
        self.assertNotIn("passport-diagnostic", diagnostic_output)
        self.assertNotIn(SAFEPAY_TEST_SETTINGS["SAFEPAY_PUBLIC_KEY"], diagnostic_output)
        self.assertNotIn(SAFEPAY_TEST_SETTINGS["SAFEPAY_SECRET_KEY"], diagnostic_output)

        checkout_url = response.json()["checkout_url"]
        parsed_url = urlparse(checkout_url)
        self.assertEqual(
            f"{parsed_url.scheme}://{parsed_url.netloc}{parsed_url.path}",
            "https://sandbox.api.getsafepay.com/embedded/",
        )
        self.assertEqual(
            parse_qs(parsed_url.query)["tracker"],
            ["track-diagnostic"],
        )
        self.assertEqual(
            parse_qs(parsed_url.query)["tbt"],
            ["passport-diagnostic"],
        )

    @override_settings(**SAFEPAY_TEST_SETTINGS)
    def test_payment_select_form_posts_with_csrf_and_redirects_after_session(self):
        from unittest.mock import Mock, patch

        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user)
        select_url = reverse("payments:payment_select", args=[self.order.id])
        page = client.get(select_url)
        self.assertContains(page, 'method="post"')
        self.assertContains(page, f'action="{select_url}"')
        self.assertContains(page, 'type="submit"')
        self.assertContains(page, "/static/js/payment.js?v=2")
        self.assertContains(
            page,
            '<input type="hidden" name="payment_method" value="Safepay">',
        )

        token = re.search(
            rb'name="csrfmiddlewaretoken" value="([^"]+)"', page.content
        ).group(1).decode()
        tracker_response = Mock()
        tracker_response.ok = True
        tracker_response.status_code = 200
        tracker_response.json.return_value = {
            "data": {"tracker": {"token": "track-browser"}}
        }
        passport_response = Mock()
        passport_response.ok = True
        passport_response.status_code = 200
        passport_response.json.return_value = {"data": "browser-passport"}
        with patch(
            "payments.safepay_service.requests.post",
            side_effect=[tracker_response, passport_response],
        ) as post:
            response = client.post(
                select_url,
                {
                    "csrfmiddlewaretoken": token,
                    "payment_method": "Safepay",
                },
            )

        self.assertEqual(response.status_code, 302)
        self.assertTrue(
            response["Location"].startswith(
                "https://sandbox.api.getsafepay.com/embedded/?"
            )
        )
        self.assertEqual(post.call_count, 2)
        self.assertEqual(self.order.transactions.get().gateway, "Safepay")

    @override_settings(**SAFEPAY_TEST_SETTINGS)
    def test_each_attempt_gets_fresh_tracker_passport_and_encoded_checkout_url(self):
        from unittest.mock import Mock, patch

        from .safepay_service import create_checkout_session

        tracker_tokens = ["track/first+=", "track/second+="]
        checkout_secrets = ["cks-first/+", "cks-second/+"]
        passport_tokens = ["passport/first+=", "passport/second+="]
        responses = []
        for tracker, checkout_secret, passport in zip(
            tracker_tokens, checkout_secrets, passport_tokens
        ):
            tracker_response = Mock()
            tracker_response.ok = True
            tracker_response.status_code = 200
            tracker_response.json.return_value = {
                "data": {
                    "tracker": {
                        "token": tracker,
                        "checkout_secret": checkout_secret,
                    }
                }
            }
            passport_response = Mock()
            passport_response.ok = True
            passport_response.status_code = 200
            passport_response.json.return_value = {
                "data": {
                    "token": passport,
                    "token_type": "Bearer",
                    "purpose": "checkout",
                    "tracker": tracker,
                    "expires_in": 900,
                    "expires_at": "2026-12-26T12:00:00Z",
                }
            }
            responses.extend((tracker_response, passport_response))

        success_url = "https://shop.example/success?next=a b&step=2"
        cancel_url = "https://shop.example/cancel?from=checkout&step=1"
        with patch(
            "payments.safepay_service.requests.post", side_effect=responses
        ) as post:
            first_url, first_tracker = create_checkout_session(
                self.order, success_url, cancel_url
            )
            second_url, second_tracker = create_checkout_session(
                self.order, success_url, cancel_url
            )

        self.assertEqual(first_tracker, tracker_tokens[0])
        self.assertEqual(second_tracker, tracker_tokens[1])
        self.assertNotEqual(first_tracker, second_tracker)
        self.assertEqual(post.call_count, 4)
        for attempt, tracker, checkout_secret, passport, url in zip(
            (0, 1), tracker_tokens, checkout_secrets, passport_tokens,
            (first_url, second_url),
        ):
            passport_call = post.call_args_list[attempt * 2 + 1]
            self.assertEqual(
                passport_call.args[0],
                "https://sandbox.api.getsafepay.com/order/passport/v2/token",
            )
            self.assertEqual(
                passport_call.kwargs["json"],
                {"tracker": tracker, "purpose": "checkout"},
            )
            self.assertEqual(
                passport_call.kwargs["headers"],
                {"X-SFPY-CHECKOUT-SECRET": checkout_secret},
            )
            query = parse_qs(urlparse(url).query)
            self.assertEqual(query["tracker"], [tracker])
            self.assertEqual(query["tbt"], [passport])
            self.assertEqual(query["redirect_url"], [success_url])
            self.assertEqual(query["cancel_url"], [cancel_url])

    @override_settings(**SAFEPAY_TEST_SETTINGS)
    def test_passport_for_a_different_tracker_is_rejected(self):
        from unittest.mock import Mock, patch

        from .safepay_service import SafepayError, create_checkout_session

        tracker_response = Mock()
        tracker_response.ok = True
        tracker_response.status_code = 200
        tracker_response.json.return_value = {
            "data": {
                "tracker": {
                    "token": "track-expected",
                    "checkout_secret": "checkout-secret",
                }
            }
        }
        passport_response = Mock()
        passport_response.ok = True
        passport_response.status_code = 200
        passport_response.json.return_value = {
            "data": {
                "token": "passport-token",
                "token_type": "Bearer",
                "purpose": "checkout",
                "tracker": "track-other",
            }
        }

        with patch(
            "payments.safepay_service.requests.post",
            side_effect=[tracker_response, passport_response],
        ):
            with self.assertRaisesMessage(
                SafepayError, "Safepay checkout token did not match its tracker."
            ):
                create_checkout_session(
                    self.order, "https://shop.example/success", "https://shop.example/cancel"
                )

    @override_settings(
        SAFEPAY_ENV="sandbox",
        SAFEPAY_SANDBOX_PUBLIC_KEY="",
        SAFEPAY_SANDBOX_SECRET_KEY="",
    )
    def test_payment_select_shows_error_when_sandbox_credentials_are_missing(self):
        self.client.force_login(self.user)

        response = self.client.post(
            reverse("payments:payment_select", args=[self.order.id])
        )

        self.assertEqual(response.status_code, 502)
        self.assertContains(
            response,
            "Dedicated Safepay sandbox Public and Secret keys are required",
            status_code=502,
        )
        self.assertFalse(self.order.transactions.exists())

    @override_settings(
        SAFEPAY_ENV="production",
        SAFEPAY_PUBLIC_KEY="test-secret-key",
        SAFEPAY_SECRET_KEY="test-secret-key",
        SAFEPAY_WEBHOOK_SECRET="test-webhook-secret",
    )
    def test_secret_key_cannot_be_used_as_merchant_api_key(self):
        from unittest.mock import patch

        self.client.force_login(self.user)
        with patch("payments.safepay_service.requests.post") as post:
            response = self.client.post(
                reverse("payments:checkout_session", args=[self.order.id])
            )

        self.assertEqual(response.status_code, 502)
        self.assertEqual(
            response.json()["detail"],
            "SAFEPAY_PUBLIC_KEY must be the full Safepay Public key "
            "in sec_<UUID> format.",
        )
        post.assert_not_called()
        self.assertFalse(self.order.transactions.exists())

    @override_settings(
        SAFEPAY_ENV="production",
        SAFEPAY_PUBLIC_KEY="11111111-1111-4111-8111-111111111111",
        SAFEPAY_SECRET_KEY="test-secret-key",
        SAFEPAY_WEBHOOK_SECRET="test-webhook-secret",
    )
    def test_bare_uuid_is_not_accepted_as_public_key(self):
        from unittest.mock import patch

        self.client.force_login(self.user)
        with patch("payments.safepay_service.requests.post") as post:
            response = self.client.post(
                reverse("payments:checkout_session", args=[self.order.id])
            )

        self.assertEqual(response.status_code, 502)
        self.assertEqual(
            response.json()["detail"],
            "SAFEPAY_PUBLIC_KEY must be the full Safepay Public key "
            "in sec_<UUID> format.",
        )
        post.assert_not_called()
        self.assertFalse(self.order.transactions.exists())

    @override_settings(**SAFEPAY_TEST_SETTINGS)
    def test_invalid_session_response_does_not_create_transaction(self):
        from unittest.mock import Mock, patch

        self.client.force_login(self.user)
        invalid_response = Mock()
        invalid_response.ok = True
        invalid_response.status_code = 200
        invalid_response.json.return_value = {"data": {}}

        with patch(
            "payments.safepay_service.requests.post",
            return_value=invalid_response,
        ):
            response = self.client.post(
                reverse("payments:checkout_session", args=[self.order.id]),
                {"payment_method": "Safepay"},
            )

        self.assertEqual(response.status_code, 502)
        self.assertEqual(
            response.json()["detail"],
            "Safepay response did not contain a payment tracker.",
        )
        self.assertFalse(self.order.transactions.exists())
        self.order.refresh_from_db()
        self.assertEqual(self.order.payment_method, "")

    @override_settings(**SAFEPAY_TEST_SETTINGS)
    def test_tracker_http_error_logs_sanitized_upstream_response(self):
        from unittest.mock import Mock, patch

        self.client.force_login(self.user)
        error_response = Mock()
        error_response.ok = False
        error_response.status_code = 404
        error_response.json.return_value = {
            "error": "not found",
            "api_key": SAFEPAY_TEST_SETTINGS["SAFEPAY_PUBLIC_KEY"],
            "amount": 5000,
            "customer_email": "customer@example.com",
        }

        with (
            patch(
                "payments.safepay_service.requests.post",
                return_value=error_response,
            ),
            self.assertLogs("payments.safepay_service", level="ERROR") as logs,
        ):
            response = self.client.post(
                reverse("payments:checkout_session", args=[self.order.id])
            )

        self.assertEqual(response.status_code, 502)
        self.assertIn("HTTP 404", response.json()["detail"])
        log_output = "\n".join(logs.output)
        self.assertIn("HTTP 404", log_output)
        self.assertIn("not found", log_output)
        self.assertNotIn(SAFEPAY_TEST_SETTINGS["SAFEPAY_PUBLIC_KEY"], log_output)
        self.assertNotIn("customer@example.com", log_output)
        self.assertNotIn("5000", log_output)
        self.assertNotIn("response_body", log_output)
        self.assertNotIn("url=", log_output)
        self.assertFalse(self.order.transactions.exists())

    @override_settings(**SAFEPAY_TEST_SETTINGS)
    def test_passport_http_error_does_not_create_transaction(self):
        from unittest.mock import Mock, patch

        self.client.force_login(self.user)
        tracker_response = Mock()
        tracker_response.ok = True
        tracker_response.status_code = 200
        tracker_response.json.return_value = {
            "data": {
                "tracker": {
                    "token": "track-browser",
                    "checkout_secret": "checkout-secret",
                }
            }
        }
        error_response = Mock()
        error_response.ok = False
        error_response.status_code = 401
        error_response.json.return_value = {
            "code": "invalid_passport",
            "message": (
                "passport not accepted for track-browser using "
                "test-sandbox-secret-key"
            ),
            "debug": "must not be logged",
        }

        with (
            patch(
                "payments.safepay_service.requests.post",
                side_effect=[tracker_response, error_response],
            ),
            self.assertLogs("payments.safepay_service", level="ERROR") as logs,
        ):
            response = self.client.post(
                reverse("payments:checkout_session", args=[self.order.id])
            )

        self.assertEqual(response.status_code, 502)
        self.assertIn("HTTP 401", response.json()["detail"])
        log_output = "\n".join(logs.output)
        self.assertIn("code=invalid_passport", log_output)
        self.assertIn("passport not accepted", log_output)
        self.assertNotIn("test-sandbox-secret-key", log_output)
        self.assertNotIn("track-browser", log_output)
        self.assertNotIn("must not be logged", log_output)
        self.assertNotIn("url=", log_output)
        self.assertFalse(self.order.transactions.exists())

    @override_settings(**SAFEPAY_TEST_SETTINGS)
    def test_session_api_returns_error_when_tracker_or_passport_fails(self):
        from unittest.mock import Mock, patch

        self.client.force_login(self.user)
        tracker_failure = Mock()
        tracker_failure.ok = False
        tracker_failure.status_code = 503
        tracker_failure.json.return_value = {
            "code": "tracker_unavailable",
            "message": "temporarily unavailable",
        }

        tracker_success = Mock()
        tracker_success.ok = True
        tracker_success.status_code = 201
        tracker_success.json.return_value = {
            "data": {
                "tracker": {
                    "token": "track-for-failing-passport",
                    "checkout_secret": "cks-for-failing-passport",
                }
            }
        }
        passport_failure = Mock()
        passport_failure.ok = False
        passport_failure.status_code = 401
        passport_failure.json.return_value = {
            "code": "invalid_checkout_secret",
            "message": "checkout secret rejected",
        }

        url = reverse("payments:checkout_session", args=[self.order.id])
        for responses, expected_calls in (
            ([tracker_failure], 1),
            ([tracker_success, passport_failure], 2),
        ):
            with self.subTest(expected_calls=expected_calls):
                with patch(
                    "payments.safepay_service.requests.post",
                    side_effect=responses,
                ) as post:
                    response = self.client.post(url)

                self.assertEqual(response.status_code, 502)
                self.assertEqual(post.call_count, expected_calls)
                self.assertNotIn("checkout_url", response.json())
                self.assertFalse(self.order.transactions.exists())
                self.order.refresh_from_db()
                self.assertEqual(self.order.payment_method, "")

    @override_settings(**SAFEPAY_TEST_SETTINGS)
    def test_signed_webhook_marks_paid_and_fulfills_once(self):
        self.add_safepay_transaction()
        payload = self.webhook_payload()

        response = self.post_webhook(payload)
        self.assertEqual(response.status_code, 200)
        self.order.refresh_from_db()
        self.product.refresh_from_db()
        self.assertEqual(self.order.status, "Paid")
        self.assertEqual(self.product.stock, 5)
        self.assertEqual(self.order.transactions.get().status, "Success")
        self.assertFalse(self.cart.items.exists())

        duplicate = self.post_webhook(payload)
        self.assertEqual(duplicate.status_code, 200)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 5)

    @override_settings(**SAFEPAY_TEST_SETTINGS)
    def test_v3_webhook_marks_paid_and_fulfills_once(self):
        tracker = "track-v3"
        self.add_safepay_transaction(tracker=tracker)
        payload = self.v3_webhook_payload(tracker=tracker)

        response = self.post_webhook(payload)

        self.assertEqual(response.status_code, 200)
        self.order.refresh_from_db()
        self.product.refresh_from_db()
        self.assertEqual(self.order.status, "Paid")
        self.assertEqual(self.product.stock, 5)
        self.assertEqual(self.order.transactions.get().status, "Success")

        duplicate = self.post_webhook(payload)
        self.assertEqual(duplicate.status_code, 200)
        self.product.refresh_from_db()
        self.assertEqual(self.product.stock, 5)

    @override_settings(**SAFEPAY_TEST_SETTINGS)
    def test_legacy_webhook_matches_tracker_based_transaction(self):
        tracker = "track-legacy"
        self.add_safepay_transaction(tracker=tracker)
        payload = self.webhook_payload()
        payload["data"]["notification"]["tracker"] = tracker

        response = self.post_webhook(payload)

        self.assertEqual(response.status_code, 200)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, "Paid")

    @override_settings(**SAFEPAY_TEST_SETTINGS)
    def test_v3_webhook_amount_mismatch_does_not_fulfill(self):
        tracker = "track-v3"
        self.add_safepay_transaction(tracker=tracker)
        response = self.post_webhook(
            self.v3_webhook_payload(tracker=tracker, amount=4999)
        )

        self.assertEqual(response.status_code, 400)
        self.order.refresh_from_db()
        self.product.refresh_from_db()
        self.assertEqual(self.order.status, "Pending")
        self.assertEqual(self.product.stock, 7)

    @override_settings(**SAFEPAY_TEST_SETTINGS)
    def test_v3_webhook_currency_mismatch_does_not_fulfill(self):
        tracker = "track-v3"
        self.add_safepay_transaction(tracker=tracker)
        response = self.post_webhook(
            self.v3_webhook_payload(tracker=tracker, currency="USD")
        )

        self.assertEqual(response.status_code, 400)
        self.order.refresh_from_db()
        self.product.refresh_from_db()
        self.assertEqual(self.order.status, "Pending")
        self.assertEqual(self.product.stock, 7)

    @override_settings(**SAFEPAY_TEST_SETTINGS)
    def test_v3_non_success_webhook_leaves_order_pending(self):
        tracker = "track-v3"
        self.add_safepay_transaction(tracker=tracker)
        response = self.post_webhook(
            self.v3_webhook_payload(tracker=tracker, state="TRACKER_ENROLLED")
        )

        self.assertEqual(response.status_code, 200)
        self.order.refresh_from_db()
        self.product.refresh_from_db()
        self.assertEqual(self.order.status, "Pending")
        self.assertEqual(self.product.stock, 7)

    @override_settings(**SAFEPAY_TEST_SETTINGS)
    def test_invalid_webhook_signature_does_not_update_order(self):
        self.add_safepay_transaction()
        response = self.post_webhook(self.webhook_payload(), signature="invalid")

        self.assertEqual(response.status_code, 400)
        self.order.refresh_from_db()
        self.product.refresh_from_db()
        self.assertEqual(self.order.status, "Pending")
        self.assertEqual(self.product.stock, 7)

    @override_settings(**SAFEPAY_TEST_SETTINGS)
    def test_webhook_amount_mismatch_does_not_fulfill(self):
        self.add_safepay_transaction()
        response = self.post_webhook(self.webhook_payload(amount="49.99"))

        self.assertEqual(response.status_code, 400)
        self.order.refresh_from_db()
        self.product.refresh_from_db()
        self.assertEqual(self.order.status, "Pending")
        self.assertEqual(self.product.stock, 7)

    @override_settings(**SAFEPAY_TEST_SETTINGS)
    def test_webhook_currency_mismatch_does_not_fulfill(self):
        self.add_safepay_transaction()
        response = self.post_webhook(self.webhook_payload(currency="USD"))

        self.assertEqual(response.status_code, 400)
        self.order.refresh_from_db()
        self.product.refresh_from_db()
        self.assertEqual(self.order.status, "Pending")
        self.assertEqual(self.product.stock, 7)

    @override_settings(**SAFEPAY_TEST_SETTINGS)
    def test_unmapped_non_paid_webhook_leaves_order_pending(self):
        self.add_safepay_transaction()
        response = self.post_webhook(self.webhook_payload(state="UNMAPPED"))

        self.assertEqual(response.status_code, 200)
        self.order.refresh_from_db()
        self.product.refresh_from_db()
        self.assertEqual(self.order.status, "Pending")
        self.assertEqual(self.product.stock, 7)

    @override_settings(**SAFEPAY_TEST_SETTINGS)
    def test_paid_webhook_does_not_oversell_if_stock_changed(self):
        self.add_safepay_transaction()
        self.product.stock = 1
        self.product.save(update_fields=["stock"])

        response = self.post_webhook(self.webhook_payload())

        self.assertEqual(response.status_code, 200)
        self.order.refresh_from_db()
        self.product.refresh_from_db()
        self.assertEqual(self.order.status, "Failed")
        self.assertEqual(self.product.stock, 1)

    @override_settings(**SAFEPAY_TEST_SETTINGS)
    def test_signed_browser_return_does_not_mark_order_paid(self):
        self.client.force_login(self.user)
        tracker = "signed-tracker"
        signature = hmac.new(
            SAFEPAY_TEST_SETTINGS["SAFEPAY_SECRET_KEY"].encode("utf-8"),
            tracker.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()

        response = self.client.post(
            reverse("payments:safepay_return", args=[self.order.id]),
            {"tracker": tracker, "sig": signature},
        )

        self.assertEqual(response.status_code, 200)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, "Pending")

    def test_cancel_redirect_does_not_change_order_status(self):
        self.client.force_login(self.user)
        response = self.client.get(
            reverse("payments:safepay_cancel", args=[self.order.id])
        )

        self.assertEqual(response.status_code, 200)
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, "Pending")

    @override_settings(SAFEPAY_SECRET_KEY="bar")
    def test_return_signature_matches_official_node_sdk_fixture(self):
        self.assertTrue(
            verify_success_signature(
                "1234",
                "530fdbcf1bf498aff65e42faff0791c366b0794dbe2e7bc1681ba1837b0c7a25",
            )
        )

    @override_settings(**SAFEPAY_TEST_SETTINGS)
    def test_webhook_signature_covers_the_complete_event_payload(self):
        payload = self.v3_webhook_payload()
        raw_body, signature = self.signed_webhook(payload)

        self.assertEqual(verify_webhook(raw_body, signature), payload)

        changed_envelope = payload.copy()
        changed_envelope["type"] = "payment.failed"
        changed_body = json.dumps(
            changed_envelope, ensure_ascii=False, separators=(",", ":")
        ).encode("utf-8")
        self.assertIsNone(verify_webhook(changed_body, signature))

    @override_settings(**SAFEPAY_TEST_SETTINGS)
    def test_webhook_signature_uses_exact_raw_body_formatting(self):
        payload = self.v3_webhook_payload()
        formatted_bodies = [
            json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8"),
            json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8"),
        ]

        signatures = []
        for raw_body in formatted_bodies:
            signature = hmac.new(
                SAFEPAY_TEST_SETTINGS["SAFEPAY_WEBHOOK_SECRET"].encode("utf-8"),
                raw_body,
                hashlib.sha512,
            ).hexdigest()
            signatures.append(signature)
            self.assertEqual(verify_webhook(raw_body, signature), payload)

        self.assertIsNone(
            verify_webhook(formatted_bodies[1], signatures[0])
        )
        self.assertIsNone(
            verify_webhook(formatted_bodies[2], signatures[1])
        )
