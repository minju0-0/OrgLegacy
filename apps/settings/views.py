import json

from django.contrib import messages
from django.contrib.auth import logout, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.sessions.models import Session
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.accounts.models import EventLog, HandoverNote, Membership, SupplierRating, UserSession
from apps.accounts.signals import sync_user_session
from apps.shared.http import fail, json_login_required, read_json
from apps.shared.selectors import _ago, ay_label

from .forms import AccountDeleteForm, StyledPasswordChangeForm
from .preferences import CATALOG, groups


def _valid_pref_keys():
    return {
        item["key"]: {ch for ch in ("in_app", "email") if item[ch] is not None}
        for group in CATALOG
        for item in group["items"]
    }


def _session_list(request):
    sync_user_session(request, request.user)
    current_key = request.session.session_key
    valid_keys = set(Session.objects.filter(expire_date__gt=timezone.now()).values_list("session_key", flat=True))
    stale_ids = []
    out = []
    for s in UserSession.objects.filter(user=request.user).order_by("-last_active", "-pk"):
        if s.session_key != current_key and s.session_key not in valid_keys:
            stale_ids.append(s.pk)
            continue
        is_current = s.session_key == current_key
        out.append({
            "id": s.pk,
            "device": s.device,
            "kind": s.kind,
            "place": s.place or "Unknown location",
            "last_active": "Active now" if is_current else _ago(s.last_active),
            "current": is_current,
        })
    if stale_ids:
        UserSession.objects.filter(pk__in=stale_ids).delete()
    out.sort(key=lambda r: not r["current"])
    return out


@login_required
def settings_view(request):
    """Account management: change password, manage sessions, notification preferences, export data, delete account."""
    password_form = StyledPasswordChangeForm(user=request.user)
    delete_form = AccountDeleteForm()

    if request.method == "POST":
        form_name = request.POST.get("form_name")

        if form_name == "change_password":
            password_form = StyledPasswordChangeForm(user=request.user, data=request.POST)
            if password_form.is_valid():
                user = password_form.save()
                update_session_auth_hash(request, user)
                sync_user_session(request, user)
                messages.success(request, "Your password has been changed.")
                return redirect("settings")

        elif form_name == "delete_account":
            delete_form = AccountDeleteForm(request.POST)
            if delete_form.is_valid():
                user = request.user
                logout(request)
                user.delete()
                messages.info(request, "Your account has been permanently deleted.")
                return redirect("login")

    saved_prefs = request.user.notification_prefs or {}
    context = {
        "password_form": password_form,
        "delete_form": delete_form,
        "notification_groups": groups(saved_prefs),
        "sessions": _session_list(request),
    }
    return render(request, "settings/settings.html", context)


@require_POST
@json_login_required
def save_notifications_view(request):
    """Hook settings:save-notifications. Persists preferences to User.notification_prefs."""
    data = read_json(request)
    raw_prefs = data.get("prefs") if isinstance(data.get("prefs"), dict) else data
    if not isinstance(raw_prefs, dict):
        return fail("Invalid preferences payload.")
    allowed = _valid_pref_keys()
    cleaned = {}
    for key, channels in allowed.items():
        incoming = raw_prefs.get(key)
        if isinstance(incoming, dict):
            cleaned[key] = {ch: bool(incoming[ch]) for ch in channels if ch in incoming}
    request.user.notification_prefs = cleaned
    request.user.save(update_fields=["notification_prefs"])
    return JsonResponse({"saved": True})


@require_POST
@json_login_required
def sign_out_session_view(request, pk):
    """Hook security:sign-out-session."""
    sess = get_object_or_404(UserSession, pk=pk, user=request.user)
    if sess.session_key == request.session.session_key:
        return fail("Use Log out in the sidebar to sign out of this device.")
    Session.objects.filter(session_key=sess.session_key).delete()
    sess.delete()
    return JsonResponse({"signed_out": True})


@require_POST
@json_login_required
def sign_out_all_sessions_view(request):
    """Hook security:sign-out-all."""
    current_key = request.session.session_key
    others = UserSession.objects.filter(user=request.user).exclude(session_key=current_key)
    keys = list(others.values_list("session_key", flat=True))
    if keys:
        Session.objects.filter(session_key__in=keys).delete()
        others.delete()
    return JsonResponse({"signed_out_count": len(keys)})


@require_POST
@json_login_required
def export_request_view(request):
    """Hook account:export. Returns {url} for downloading the user's archive JSON."""
    return JsonResponse({"url": reverse("settings_export_download")})


@login_required
def export_download_view(request):
    """Download a JSON copy of the user's profile, memberships, and authored entries."""
    u = request.user
    memberships = [
        {
            "organization": m.organization.name,
            "academic_year": ay_label(m.term.label),
            "role": m.get_role_display(),
            "committee": m.committee.name if m.committee else "",
            "title": m.title,
        }
        for m in Membership.objects.filter(user=u).select_related("organization", "term", "committee")
    ]
    logs = [
        {
            "event": log.event.title,
            "what_happened": log.what_happened,
            "challenges_lessons": log.challenges_lessons,
            "created_at": log.created_at.isoformat(),
        }
        for log in EventLog.objects.filter(author=u).select_related("event")
    ]
    notes = [
        {
            "organization": n.organization.name,
            "academic_year": ay_label(n.term.label),
            "scope": n.get_scope_display(),
            "content": n.content,
            "created_at": n.created_at.isoformat(),
        }
        for n in HandoverNote.objects.filter(author=u).select_related("organization", "term")
    ]
    ratings = [
        {
            "supplier": r.supplier.name,
            "score": r.score,
            "comment": r.comment,
        }
        for r in SupplierRating.objects.filter(rated_by=u).select_related("supplier")
    ]
    payload = {
        "account": {
            "username": u.username,
            "full_name": u.get_full_name(),
            "email": u.email,
            "course": u.course,
            "year_level": u.year_level,
            "contact_number": u.contact_number,
            "bio": u.bio,
            "date_joined": u.date_joined.isoformat(),
        },
        "notification_preferences": u.notification_prefs,
        "memberships": memberships,
        "event_logs": logs,
        "handover_notes": notes,
        "supplier_ratings": ratings,
    }
    response = HttpResponse(
        json.dumps(payload, indent=2),
        content_type="application/json",
    )
    response["Content-Disposition"] = f'attachment; filename="orglegacy-{u.username}-data.json"'
    return response
