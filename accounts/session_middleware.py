from math import isfinite

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import logout
from django.contrib.auth.views import redirect_to_login
from django.core import signing
from django.shortcuts import resolve_url
from django.utils import timezone

from .session import (
    SESSION_DEADLINE_KEY,
    SESSION_TIMEOUT_COOKIE,
    SESSION_TIMEOUT_SECONDS,
)


_TIMEOUT_MESSAGE = "Your session has expired. Please log in again."
_TIMEOUT_COOKIE_MAX_AGE = 60 * 60 * 24 * 30


class AbsoluteSessionTimeoutMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        now = timezone.now().timestamp()
        session_deadline = request.session.get(SESSION_DEADLINE_KEY)
        timeout_cookie_deadline = self._read_timeout_cookie(request)
        expired_session = False

        if request.user.is_authenticated and not request.user.is_staff:
            if session_deadline is None:
                session_deadline = now + SESSION_TIMEOUT_SECONDS
                request.session.set_expiry(SESSION_TIMEOUT_SECONDS)
                request.session[SESSION_DEADLINE_KEY] = session_deadline

            if not self._is_valid_deadline(session_deadline) or now >= float(
                session_deadline
            ):
                expired_session = True

        elif timeout_cookie_deadline is not None and now >= timeout_cookie_deadline:
            expired_session = True

        if expired_session:
            logout(request)
            messages.warning(request, _TIMEOUT_MESSAGE)
            request.COOKIES.pop(SESSION_TIMEOUT_COOKIE, None)
            if request.path_info != resolve_url(settings.LOGIN_URL):
                response = redirect_to_login(
                    request.get_full_path(),
                    login_url=resolve_url(settings.LOGIN_URL),
                )
                self._delete_timeout_cookie(response)
                return response

        response = self.get_response(request)
        if request.user.is_authenticated and not request.user.is_staff:
            session_deadline = request.session.get(SESSION_DEADLINE_KEY)
            if session_deadline is not None and self._read_timeout_cookie(request) is None:
                signed_deadline = signing.dumps(
                    session_deadline,
                    salt="accounts.absolute_session_timeout",
                )
                response.set_cookie(
                    SESSION_TIMEOUT_COOKIE,
                    signed_deadline,
                    max_age=_TIMEOUT_COOKIE_MAX_AGE,
                    httponly=True,
                    secure=settings.SESSION_COOKIE_SECURE,
                    samesite=settings.SESSION_COOKIE_SAMESITE,
                )
        elif request.path_info == resolve_url("accounts:logout") or expired_session:
            self._delete_timeout_cookie(response)
        return response

    @staticmethod
    def _is_valid_deadline(value):
        try:
            return isfinite(float(value))
        except (TypeError, ValueError):
            return False

    @classmethod
    def _read_timeout_cookie(cls, request):
        value = request.COOKIES.get(SESSION_TIMEOUT_COOKIE)
        if not value:
            return None
        try:
            deadline = signing.loads(
                value,
                salt="accounts.absolute_session_timeout",
            )
        except signing.BadSignature:
            return None
        return float(deadline) if cls._is_valid_deadline(deadline) else None

    @staticmethod
    def _delete_timeout_cookie(response):
        response.delete_cookie(
            SESSION_TIMEOUT_COOKIE,
            path=settings.SESSION_COOKIE_PATH,
            domain=settings.SESSION_COOKIE_DOMAIN,
            samesite=settings.SESSION_COOKIE_SAMESITE,
        )
