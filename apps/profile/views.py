import base64

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from apps.accounts.models import Event, EventLog, HandoverNote, SupplierRating
from apps.shared.http import fail, json_login_required
from apps.shared.selectors import memberships_for_profile

from .forms import UserDetailsForm

MAX_AVATAR_BYTES = 2 * 1024 * 1024
ALLOWED_AVATAR_TYPES = ("image/jpeg", "image/png", "image/webp")


def _valid_image_magic(content_type, raw):
    if content_type == "image/jpeg":
        return raw.startswith(b"\xff\xd8\xff")
    if content_type == "image/png":
        return raw.startswith(b"\x89PNG\r\n\x1a\n")
    if content_type == "image/webp":
        return len(raw) >= 12 and raw[:4] == b"RIFF" and raw[8:12] == b"WEBP"
    return False


@login_required
def profile_view(request):
    """Profile screen: personal details, shelf of seats, contribution counts, and memberships ledger."""
    if request.method == "POST":
        user_form = UserDetailsForm(request.POST, instance=request.user)
        if user_form.is_valid():
            user_form.save()
            messages.success(request, "Your profile has been updated.")
            return redirect("profile")
    else:
        user_form = UserDetailsForm(instance=request.user)

    seats = memberships_for_profile(request.user)
    events_count = Event.objects.filter(created_by=request.user).count()
    logs_count = EventLog.objects.filter(author=request.user).count()
    notes_count = HandoverNote.objects.filter(author=request.user).count()
    ratings_count = SupplierRating.objects.filter(rated_by=request.user).count()

    profile_stats = []
    if seats or events_count or logs_count or notes_count or ratings_count:
        profile_stats = [
            {"label": "Events planned", "value": events_count},
            {"label": "Event logs", "value": logs_count},
            {"label": "Suppliers rated", "value": ratings_count},
            {"label": "Handover notes", "value": notes_count},
        ]

    context = {
        "user_form": user_form,
        "organizations": seats,
        "profile_stats": profile_stats,
        "avatar_url": request.user.avatar_url or None,
        "seat_count": len(seats),
        "organization_count": len({s["id"] for s in seats}),
    }
    return render(request, "profile/profile.html", context)


@require_POST
@json_login_required
def avatar_save_view(request):
    """Hook profile:avatar-save."""
    f = request.FILES.get("avatar")
    if not f:
        return fail("Choose a photo first.")
    if f.content_type not in ALLOWED_AVATAR_TYPES:
        return fail("Use a JPG, PNG or WebP photo.")
    if f.size > MAX_AVATAR_BYTES:
        return fail("The limit is 2 MB.")
    raw = f.read()
    if not _valid_image_magic(f.content_type, raw):
        return fail("That file does not look like a valid JPG, PNG or WebP image.")
    encoded = base64.b64encode(raw).decode("ascii")
    data_url = f"data:{f.content_type};base64,{encoded}"
    request.user.avatar_url = data_url
    request.user.save(update_fields=["avatar_url"])
    return JsonResponse({"avatar_url": data_url})


@require_POST
@json_login_required
def avatar_remove_view(request):
    """Hook profile:avatar-remove."""
    if request.user.avatar_url:
        request.user.avatar_url = ""
        request.user.save(update_fields=["avatar_url"])
    return JsonResponse({"removed": True})
