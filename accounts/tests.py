from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth.models import User
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from .session import SESSION_DEADLINE_KEY, SESSION_TIMEOUT_SECONDS


class LoginRedirectTests(TestCase):
    def setUp(self):
        User.objects.create_user(username="member", password="pass12345")

    def test_login_rejects_external_next_url(self):
        response = self.client.post(
            reverse("accounts:login") + "?next=https://example.com/",
            {"username": "member", "password": "pass12345"},
        )

        self.assertRedirects(
            response,
            reverse("store:home"),
            fetch_redirect_response=False,
        )

    def test_login_allows_same_host_next_url(self):
        response = self.client.post(
            reverse("accounts:login") + "?next=/accounts/orders/",
            {"username": "member", "password": "pass12345"},
        )

        self.assertRedirects(
            response,
            "/accounts/orders/",
            fetch_redirect_response=False,
        )


class AbsoluteSessionTimeoutTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="timed-member",
            password="pass12345",
        )

    def login(self, client=None, username="timed-member"):
        client = client or self.client
        return client.post(
            reverse("accounts:login"),
            {"username": username, "password": "pass12345"},
        )

    def expire_client_session(self, client=None):
        client = client or self.client
        session = client.session
        session[SESSION_DEADLINE_KEY] = timezone.now().timestamp() - 1
        session.save()

    def test_login_starts_fresh_600_second_authenticated_session(self):
        session = self.client.session
        session["anonymous_data"] = "retained"
        session.save()
        old_session_key = session.session_key

        response = self.login()

        self.assertEqual(response.status_code, 302)
        session = self.client.session
        self.assertNotEqual(session.session_key, old_session_key)
        self.assertEqual(session.get_expiry_age(), SESSION_TIMEOUT_SECONDS)
        self.assertGreater(
            session[SESSION_DEADLINE_KEY],
            timezone.now().timestamp(),
        )
        self.assertEqual(session["_auth_user_id"], str(self.user.pk))
        self.assertIn("storefront_session_deadline", response.cookies)

    def test_normal_browsing_does_not_extend_the_absolute_deadline(self):
        self.login()
        session = self.client.session
        original_deadline = session[SESSION_DEADLINE_KEY]

        response = self.client.get("/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            self.client.session[SESSION_DEADLINE_KEY],
            original_deadline,
        )

    def test_session_expires_at_600_seconds_even_after_activity(self):
        started_at = timezone.now()
        with patch("accounts.session.timezone.now", return_value=started_at):
            self.login()

        with patch(
            "accounts.session_middleware.timezone.now",
            return_value=started_at + timedelta(seconds=599),
        ):
            active_response = self.client.get("/")
        self.assertEqual(active_response.status_code, 200)

        with patch(
            "accounts.session_middleware.timezone.now",
            return_value=started_at + timedelta(seconds=600),
        ):
            expired_response = self.client.get(reverse("accounts:profile"))
        self.assertEqual(expired_response.status_code, 302)
        self.assertEqual(
            expired_response["Location"],
            "/accounts/login/?next=/accounts/profile/",
        )
        login_page = self.client.get(expired_response["Location"])
        self.assertContains(
            login_page,
            "Your session has expired. Please log in again.",
        )

    def test_expired_session_is_logged_out_and_shows_message(self):
        self.login()
        self.expire_client_session()

        response = self.client.get(reverse("accounts:profile"))

        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            response["Location"],
            "/accounts/login/?next=/accounts/profile/",
        )
        login_page = self.client.get(response["Location"])
        self.assertContains(
            login_page,
            "Your session has expired. Please log in again.",
        )
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_expired_session_cannot_start_payment_or_place_order(self):
        from django.urls import reverse

        self.login()
        self.expire_client_session()

        payment_response = self.client.post(
            reverse("payments:checkout_session", args=[1]),
            {"payment_method": "Safepay"},
        )
        self.assertEqual(payment_response.status_code, 302)
        self.assertTrue(payment_response["Location"].startswith("/accounts/login/"))

        self.login()
        self.expire_client_session()
        order_response = self.client.post(reverse("orders:checkout"))
        self.assertEqual(order_response.status_code, 302)
        self.assertTrue(order_response["Location"].startswith("/accounts/login/"))

    def test_user_can_log_in_again_after_session_expiration(self):
        self.login()
        self.expire_client_session()
        self.client.get(reverse("accounts:profile"))

        response = self.login()

        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.client.session["_auth_user_id"], str(self.user.pk))

    def test_login_form_remains_usable_when_the_expiry_marker_is_stale(self):
        self.login()
        self.expire_client_session()

        response = self.login()

        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.client.session["_auth_user_id"], str(self.user.pk))
        self.assertIn("storefront_session_deadline", response.cookies)

    def test_logout_invalidates_session_and_timeout_marker(self):
        self.login()

        response = self.client.get(reverse("accounts:logout"))

        self.assertEqual(response.status_code, 302)
        self.assertNotIn("_auth_user_id", self.client.session)
        self.assertTrue(
            response.cookies["storefront_session_deadline"]["max-age"] in ("0", 0)
        )

    def test_staff_admin_session_is_not_given_storefront_timeout(self):
        staff = User.objects.create_user(
            username="staff-member",
            password="pass12345",
            is_staff=True,
        )

        response = self.login(username=staff.username)

        self.assertEqual(response.status_code, 302)
        self.assertNotIn("storefront_session_deadline", response.cookies)
        self.assertEqual(self.client.get("/admin/").status_code, 200)

    def test_authenticated_api_request_requires_csrf_token(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user)

        response = client.post(
            reverse("payments:checkout_session", args=[1]),
            {"payment_method": "Safepay"},
        )

        self.assertEqual(response.status_code, 403)
