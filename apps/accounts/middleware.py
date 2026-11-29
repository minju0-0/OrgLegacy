import time

from .signals import sync_user_session

REFRESH_INTERVAL_SECONDS = 300


class ActiveSessionMiddleware:
    """Periodically refreshes the current session's last_active timestamp for Security settings."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        user = getattr(request, "user", None)
        session = getattr(request, "session", None)
        if user is not None and user.is_authenticated and session is not None and session.session_key:
            now = int(time.time())
            last = session.get("_ol_sess_ts", 0)
            if now - last >= REFRESH_INTERVAL_SECONDS:
                sync_user_session(request, user)
                session["_ol_sess_ts"] = now
        return response
