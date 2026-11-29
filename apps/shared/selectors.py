"""Read-side queries shared by the Home and Profile slices.

Both pages describe the same thing: the places a user holds a seat. A seat is a
Membership (user + organization + term + role). Each record returned here is a
plain dict so templates stay free of ORM details.
"""
import re
from datetime import timedelta

from django.db.models import Count, F, Max
from django.urls import reverse
from django.utils import timezone
from django.utils.timesince import timesince

from apps.accounts.models import (
    Event,
    EventLog,
    HandoverNote,
    JoinCode,
    Membership,
    Supplier,
    Term,
    TermPlan,
    TermSignOff,
)

from . import codes

LIVE_STATUSES = (Term.Status.ACTIVE, Term.Status.PENDING_SIGNOFF)


def ay_label(label):
    """'2026-2027' or 'A.Y. 2026-2027' -> 'A.Y. 2026-2027'. One spelling everywhere: full years, plain hyphen."""
    text = re.sub(r"^\s*A\.?\s*Y\.?\s*", "", label or "", flags=re.I).strip()
    text = re.sub(r"(?<=\d)\s*[-\u2013\u2014]\s*(?=\d)", "-", text)
    return f"A.Y. {text}" if text else "A.Y."


def _records(memberships):
    """Turn Membership rows into template-ready dicts, adding headcount and a few faces per term."""
    memberships = list(memberships)
    term_ids = {m.term_id for m in memberships}

    faces = {}
    if term_ids:
        peers = (Membership.objects.filter(term_id__in=term_ids)
                 .select_related("user").order_by("created_at", "pk"))
        for peer in peers:
            bucket = faces.setdefault(peer.term_id, {})
            bucket.setdefault(peer.user_id, peer.user)   # one face per person, even with two seats

    out = []
    for m in memberships:
        people = list(faces.get(m.term_id, {}).values())
        out.append({
            "id": m.organization_id,       # the organization, so data-org="..." hooks receive an organization id
            "seat_id": m.pk,
            "name": m.organization.name,
            "acronym": m.organization.acronym,
            "role": m.get_role_display(),
            "role_code": m.role,
            "title": m.title,
            "committee": m.committee.name if m.committee else "",
            "ay": ay_label(m.term.label),
            "status": m.term.status,
            "member_count": len(people),
            "members": people[:3],
            "url": reverse("organization_detail", args=[m.organization_id]),
        })
    return out


def _base(user):
    return (Membership.objects.filter(user=user)
            .select_related("organization", "committee", "term"))


def memberships_for_profile(user):
    """Every seat the user has held, newest A.Y. first. Powers the Profile ledger."""
    return _records(_base(user).order_by("-term__start_date", "organization__name", "pk"))


def _ago(moment):
    """'Just now', '2 hours ago', '3 days ago'. One unit, like the rest of the interface."""
    if timezone.now() - moment < timedelta(minutes=1):
        return "Just now"
    return timesince(moment).split(",")[0].replace("\xa0", " ") + " ago"


def share_codes(org_ids):
    """{organization_id: newest code anyone can still redeem as a cross-committee Member}. Feeds the Home share dialog."""
    now = timezone.now()
    found = {}
    rows = (JoinCode.objects.filter(organization_id__in=org_ids, committee__isnull=True, role=JoinCode.Role.MEMBER,
                                    revoked_at__isnull=True, expires_at__gt=now, uses_count__lt=F("max_uses"))
            .order_by("-pk"))
    for row in rows:
        found.setdefault(row.organization_id, row)
    return found


def organizations_for_home(user):
    """One card per organization: the user's live seat if they have one, else their latest."""
    rank = {"EXECUTIVE": 0, "COMMITTEE_HEAD": 1, "MEMBER": 2}
    best = {}
    for m in _base(user).order_by("-term__start_date", "pk"):
        live = m.term.status in LIVE_STATUSES
        key = (not live, -m.term.start_date.toordinal(), rank.get(m.role, 3))
        cur = best.get(m.organization_id)
        if cur is None or key < cur[0]:
            best[m.organization_id] = (key, m)
    chosen = [m for _, m in sorted(best.values(), key=lambda kv: (kv[0][0], kv[1].organization.name.lower()))]
    records = _records(chosen)

    term_ids, org_ids = [m.term_id for m in chosen], [m.organization_id for m in chosen]
    events = dict(Event.objects.filter(term_id__in=term_ids).values_list("term_id").annotate(n=Count("pk")))
    notes = dict(HandoverNote.objects.filter(term_id__in=term_ids).values_list("term_id").annotate(n=Count("pk")))
    suppliers = dict(Supplier.objects.filter(organization_id__in=org_ids).values_list("organization_id").annotate(n=Count("pk")))

    latest_seat = dict(Membership.objects.filter(term_id__in=term_ids).values_list("term_id").annotate(t=Max("created_at")))
    latest_note = dict(HandoverNote.objects.filter(term_id__in=term_ids).values_list("term_id").annotate(t=Max("created_at")))
    latest_log = dict(EventLog.objects.filter(event__term_id__in=term_ids).values_list("event__term_id").annotate(t=Max("created_at")))
    latest_signoff = dict(TermSignOff.objects.filter(term_id__in=term_ids).values_list("term_id").annotate(t=Max("submitted_at")))

    for m, record in zip(chosen, records):
        record["counts"] = {
            "events": events.get(m.term_id, 0),
            "suppliers": suppliers.get(m.organization_id, 0),
            "notes": notes.get(m.term_id, 0),
        }
        if m.term.status == Term.Status.CLOSED:
            record["last_activity"] = f"Closed {m.term.end_date:%-d %b %Y}"
        else:
            stamps = [
                t for t in (
                    latest_seat.get(m.term_id),
                    latest_note.get(m.term_id),
                    latest_log.get(m.term_id),
                    latest_signoff.get(m.term_id),
                ) if t is not None
            ]
            if stamps:
                record["last_activity"] = "Active " + _ago(max(stamps)).lower()

    sharers = [m.organization_id for m in chosen if m.role == "EXECUTIVE" and m.term.status == Term.Status.ACTIVE]
    live_codes = share_codes(sharers)
    for record in records:
        if record["id"] in sharers:
            record["can_share_code"] = True
            code = live_codes.get(record["id"])
            if code:
                record["join_code"] = code.code
                record["join_code_expires"] = codes.expires_text(code)
    return records


def attention_for_home(user, limit=20):
    """Real to-dos across organizations:
    1. Executive sign-offs awaiting this user's approval (PENDING_SIGNOFF).
    2. Handover notes needed from this Executive or Committee Head when Next A.Y. plan is set up.
    3. Events this user volunteered for whose day has arrived and they haven't logged yet.
    4. Join codes the person issued that stop working within two days.
    """
    items = []

    # 1. Pending Executive approvals
    exec_pending_seats = (
        Membership.objects.filter(
            user=user,
            role=Membership.Role.EXECUTIVE,
            term__status=Term.Status.PENDING_SIGNOFF,
        )
        .select_related("organization", "term")
        .order_by("organization__name")
    )
    approved_term_ids = set(
        TermSignOff.objects.filter(
            executive=user, decision=TermSignOff.Decision.APPROVED
        ).values_list("term_id", flat=True)
    )
    seen_approval_terms = set()
    for seat in exec_pending_seats:
        if seat.term_id in approved_term_ids or seat.term_id in seen_approval_terms:
            continue
        seen_approval_terms.add(seat.term_id)
        items.append({
            "id": f"signoff-{seat.term_id}",
            "kind": "approval",
            "title": "Handover is awaiting your approval",
            "org": seat.organization.name,
            "ay": ay_label(seat.term.label),
            "stamp": "Awaiting approval",
            "action": "Approve",
            "url": reverse("signoff_page", args=[seat.organization_id]),
        })

    # 2. Handover notes needed when a TermPlan exists on an ACTIVE term
    officer_active_seats = (
        Membership.objects.filter(
            user=user,
            role__in=[Membership.Role.EXECUTIVE, Membership.Role.COMMITTEE_HEAD],
            term__status=Term.Status.ACTIVE,
        )
        .select_related("organization", "term", "committee")
        .order_by("organization__name")
    )
    planned_term_ids = set(
        TermPlan.objects.filter(
            term_id__in={s.term_id for s in officer_active_seats}
        ).values_list("term_id", flat=True)
    )
    authored_note_term_ids = set(
        HandoverNote.objects.filter(author=user).values_list("term_id", flat=True)
    )
    seen_handover_terms = set()
    for seat in officer_active_seats:
        if (
            seat.term_id not in planned_term_ids
            or seat.term_id in authored_note_term_ids
            or seat.term_id in seen_handover_terms
        ):
            continue
        seen_handover_terms.add(seat.term_id)
        items.append({
            "id": f"handover-{seat.term_id}",
            "kind": "handover",
            "title": "Write your handover note for the next officers",
            "org": seat.organization.name,
            "ay": ay_label(seat.term.label),
            "action": "Write note",
            "url": reverse("handover_list", args=[seat.organization_id]),
        })

    # 3. Events this user volunteered for whose day has arrived and has no log by them yet
    today = timezone.localdate()
    active_org_ids = Membership.objects.filter(
        user=user, term__status=Term.Status.ACTIVE
    ).values("organization_id")
    logged_event_ids = set(EventLog.objects.filter(author=user).values_list("event_id", flat=True))
    unlogged_events = (
        Event.objects.filter(
            volunteers=user,
            organization_id__in=active_org_ids,
            term__status=Term.Status.ACTIVE,
            date__lte=today,
        )
        .exclude(pk__in=logged_event_ids)
        .select_related("organization", "term")
        .order_by("-date", "-pk")
    )
    for ev in unlogged_events:
        items.append({
            "id": f"eventlog-{ev.pk}",
            "kind": "event",
            "title": f"Write your event log for {ev.title}",
            "org": ev.organization.name,
            "ay": ay_label(ev.term.label),
            "action": "Add log",
            "url": reverse("event_detail", args=[ev.organization_id, ev.pk]),
        })

    # 4. Expiring join codes within 48 hours
    now = timezone.now()
    soon = now + timedelta(hours=48)
    rows = (JoinCode.objects.filter(created_by=user, revoked_at__isnull=True, expires_at__gt=now, expires_at__lte=soon,
                                    uses_count__lt=F("max_uses"), organization__terms__status=Term.Status.ACTIVE)
            .select_related("organization", "committee").distinct().order_by("expires_at"))
    for row in rows:
        term = row.organization.terms.filter(status=Term.Status.ACTIVE).first()
        left = timesince(now, row.expires_at).split(",")[0].replace("\xa0", " ")
        items.append({
            "id": row.pk, "kind": "invite", "title": f"Your join code expires in {left}",
            "org": row.organization.name, "ay": ay_label(term.label) if term else "",
            "action": "Manage codes", "url": reverse("joincode_list", args=[row.organization_id]),
        })
    return items[:limit] if limit is not None else items


def activity_for_home(user, limit=20):
    """Recent entries across the organizations the person belongs to, newest first."""
    org_ids = list(Membership.objects.filter(user=user).values_list("organization_id", flat=True).distinct())
    if not org_ids:
        return []

    cap = limit or 50
    events = []

    for m in (
        Membership.objects.filter(organization_id__in=org_ids)
        .select_related("user", "organization", "committee", "term")
        .order_by("-created_at", "-pk")[:cap]
    ):
        who = m.user.get_full_name() or m.user.username
        founded = (
            m.role == "EXECUTIVE"
            and m.user_id == m.organization.created_by_id
            and abs(m.created_at - m.organization.created_at) < timedelta(seconds=10)
        )
        events.append((
            m.created_at,
            {
                "id": f"seat-{m.pk}",
                "actor": who,
                "text": "created the organization" if founded else
                        f"joined as {m.get_role_display()}" + (f" in {m.committee.name}" if m.committee else ""),
                "org": m.organization.acronym or m.organization.name,
                "ay": ay_label(m.term.label),
                "ago": _ago(m.created_at),
                "at": m.created_at.isoformat(),
            },
        ))

    for log in (
        EventLog.objects.filter(event__organization_id__in=org_ids, author__isnull=False)
        .select_related("author", "event__organization", "event__term")
        .order_by("-created_at", "-pk")[:cap]
    ):
        who = log.author.get_full_name() or log.author.username
        events.append((
            log.created_at,
            {
                "id": f"log-{log.pk}",
                "actor": who,
                "text": f"logged {log.event.title}",
                "org": log.event.organization.acronym or log.event.organization.name,
                "ay": ay_label(log.event.term.label),
                "ago": _ago(log.created_at),
                "at": log.created_at.isoformat(),
            },
        ))

    for note in (
        HandoverNote.objects.filter(organization_id__in=org_ids)
        .select_related("author", "organization", "committee", "term")
        .order_by("-created_at", "-pk")[:cap]
    ):
        who = note.author.get_full_name() or note.author.username
        where = note.committee.name if note.committee else "the organization"
        events.append((
            note.created_at,
            {
                "id": f"note-{note.pk}",
                "actor": who,
                "text": f"wrote a handover note for {where}",
                "org": note.organization.acronym or note.organization.name,
                "ay": ay_label(note.term.label),
                "ago": _ago(note.created_at),
                "at": note.created_at.isoformat(),
            },
        ))

    for signoff in (
        TermSignOff.objects.filter(term__organization_id__in=org_ids)
        .select_related("executive", "term__organization")
        .order_by("-submitted_at", "-pk")[:cap]
    ):
        who = signoff.executive.get_full_name() or signoff.executive.username
        verb = "approved handover for" if signoff.decision == TermSignOff.Decision.APPROVED else "requested changes on"
        events.append((
            signoff.submitted_at,
            {
                "id": f"signoff-{signoff.pk}",
                "actor": who,
                "text": f"{verb} {ay_label(signoff.term.label)}",
                "org": signoff.term.organization.acronym or signoff.term.organization.name,
                "ay": ay_label(signoff.term.label),
                "ago": _ago(signoff.submitted_at),
                "at": signoff.submitted_at.isoformat(),
            },
        ))

    events.sort(key=lambda item: item[0], reverse=True)
    feed = [item for _, item in events]
    return feed[:limit] if limit is not None else feed
