from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse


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
