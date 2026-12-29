from datetime import timedelta

from django.contrib.auth import login
from django.utils import timezone


SESSION_TIMEOUT_SECONDS = 600
SESSION_DEADLINE_KEY = "_storefront_session_deadline"
SESSION_TIMEOUT_COOKIE = "storefront_session_deadline"


def start_authenticated_session(request, user):
    existing_session_key = request.session.session_key
    login(request, user)
    if (
        existing_session_key
        and request.session.session_key == existing_session_key
    ):
        request.session.cycle_key()

    if user.is_staff:
        request.session.pop(SESSION_DEADLINE_KEY, None)
        request.session.set_expiry(None)
        return

    deadline = timezone.now() + timedelta(seconds=SESSION_TIMEOUT_SECONDS)
    request.session.set_expiry(SESSION_TIMEOUT_SECONDS)
    request.session[SESSION_DEADLINE_KEY] = deadline.timestamp()
