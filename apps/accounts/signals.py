from django.contrib.auth.signals import user_logged_in, user_logged_out
from django.dispatch import receiver

from .models import UserSession


def _parse_user_agent(ua):
    ua = ua or ""
    low = ua.lower()
    if "iphone" in low:
        device, kind = "iPhone", "phone"
    elif "ipad" in low:
        device, kind = "iPad", "desktop"
    elif "android" in low and "mobile" in low:
        device, kind = "Android phone", "phone"
    elif "android" in low:
        device, kind = "Android tablet", "desktop"
    elif "macintosh" in low or "mac os x" in low:
        device, kind = "Mac", "desktop"
    elif "windows" in low:
        device, kind = "Windows", "desktop"
    elif "linux" in low:
        device, kind = "Linux", "desktop"
    else:
        device, kind = "Browser session", "desktop"

    if "edg/" in low:
        browser = "Edge"
    elif "firefox/" in low:
        browser = "Firefox"
    elif "chrome/" in low or "crios/" in low:
        browser = "Chrome"
    elif "safari/" in low:
        browser = "Safari"
    else:
        browser = ""

    label = f"{browser} on {device}" if browser else device
    return label[:120], kind


def _client_place(request):
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
    ip = forwarded.split(",")[0].strip() if forwarded else request.META.get("REMOTE_ADDR", "")
    return f"IP {ip}"[:120] if ip else "Unknown location"


def sync_user_session(request, user=None):
    """Create or update the UserSession row for the current authenticated request."""
    user = user or getattr(request, "user", None)
    session = getattr(request, "session", None)
    if not user or not user.is_authenticated or session is None:
        return None
    if not session.session_key:
        session.save()
    device, kind = _parse_user_agent(request.META.get("HTTP_USER_AGENT", ""))
    place = _client_place(request)
    obj, _ = UserSession.objects.update_or_create(
        session_key=session.session_key,
        defaults={"user": user, "device": device, "kind": kind, "place": place},
    )
    return obj


@receiver(user_logged_in)
def on_user_logged_in(sender, request, user, **kwargs):
    if request is not None:
        sync_user_session(request, user)


@receiver(user_logged_out)
def on_user_logged_out(sender, request, user, **kwargs):
    session = getattr(request, "session", None)
    if session is not None and session.session_key:
        UserSession.objects.filter(session_key=session.session_key).delete()
