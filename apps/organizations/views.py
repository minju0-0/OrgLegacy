"""Organizations: charter one, look at one, and update its details.

This slice owns creating an organization (with its first A.Y. and its founding Executive),
editing its basic details (name, acronym, description), and the organization's own overview page.
"""
import re

from django.contrib import messages
from django.db import transaction
from django.http import JsonResponse
from django.shortcuts import redirect
from django.urls import reverse
from django.utils import timezone
from django.views import View
from django.views.decorators.http import require_POST
from django.views.generic import TemplateView

from apps.accounts.models import Committee, Event, HandoverNote, Membership, Organization, Supplier, Term, TermPlan
from apps.shared.http import fail, json_login_required, read_json
from apps.shared.permissions import EXECUTIVE, LIVE, OrgRoleRequiredMixin
from apps.shared.selectors import ay_label
from apps.shared.years import ay_dates, parse_ay


@require_POST
@json_login_required
def create_view(request):
    """Home hook org:create. Body {name, acronym, academicYear, description?}. Answers {url} of the new organization."""
    data = read_json(request)
    name = " ".join(str(data.get("name") or "").split())
    acronym = re.sub(r"[^A-Za-z0-9]", "", str(data.get("acronym") or "")).upper()
    years = parse_ay(str(data.get("academicYear") or ""))
    description = str(data.get("description") or "").strip()[:1000]

    if not name:
        return fail("Give the organization a name.")
    if len(name) > 150:
        return fail("Keep the name under 150 characters.")
    if len(acronym) > 12:
        return fail("Keep the acronym to 12 letters or numbers.")
    if years is None:
        return fail("Enter the A.Y. as two years in a row, like 2026-2027.")
    if Organization.objects.filter(created_by=request.user, name__iexact=name).exists():
        return fail("You already created an organization with that name.", 409)

    start, end = ay_dates(years[0])
    with transaction.atomic():
        org = Organization.objects.create(
            name=name, acronym=acronym, description=description, created_by=request.user
        )
        term = Term.objects.create(
            organization=org, label=f"A.Y. {years[0]}-{years[1]}",
            start_date=start, end_date=end, status=Term.Status.ACTIVE,
        )
        Membership.objects.create(
            user=request.user, organization=org, term=term, role=Membership.Role.EXECUTIVE,
            valid_from=start, valid_until=end,
        )

    messages.success(request, f"{org.name} is ready. You are its Executive for {ay_label(term.label)}.")
    return JsonResponse({"url": reverse("organization_detail", args=[org.pk])}, status=201)


class OrganizationEdit(OrgRoleRequiredMixin, View):
    """Update the organization's name, acronym, or description (Executives, ACTIVE A.Y. only)."""
    allowed_roles = (EXECUTIVE,)
    require_open_term = True

    def post(self, request, org_id):
        org = self.access.organization
        back = redirect(reverse("organization_detail", args=[org.pk]))
        name = " ".join((request.POST.get("name") or "").split())
        acronym = re.sub(r"[^A-Za-z0-9]", "", (request.POST.get("acronym") or "")).upper()
        description = (request.POST.get("description") or "").strip()[:1000]

        if not name:
            messages.error(request, "Give the organization a name.")
            return back
        if len(name) > 150:
            messages.error(request, "Keep the name under 150 characters.")
            return back
        if len(acronym) > 12:
            messages.error(request, "Keep the acronym to 12 letters or numbers.")
            return back

        org.name = name
        org.acronym = acronym
        org.description = description
        org.save(update_fields=["name", "acronym", "description"])
        messages.success(request, f"{org.name} details were updated.")
        return back


class OrganizationPage(OrgRoleRequiredMixin, TemplateView):
    """One organization: who you are in it, what A.Y. you are looking at, and the way into its other pages."""
    template_name = "organizations/organization.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        access, org, term = self.access, self.access.organization, self.access.term

        seats = Membership.objects.filter(organization=org, term=term)
        has_live = any(t.status in LIVE for t in org.terms.all())
        served_ids = set(
            Membership.objects.filter(user=self.request.user, organization=org).values_list("term_id", flat=True)
        )

        # A glimpse for the overview: the next event if there is one, then the most recent ones.
        today = timezone.localdate()
        events = Event.objects.filter(organization=org, term=term)
        glimpse = list(events.filter(date__gte=today).order_by("date", "pk")[:1])
        glimpse += list(events.filter(date__lt=today).order_by("-date", "-pk")[: 3 - len(glimpse)])

        # The next A.Y., if the Executives have set one up. Only meaningful while this A.Y. is still live.
        plan = TermPlan.objects.filter(term=term).first() if term.status != Term.Status.CLOSED else None

        years = list(org.terms.order_by("start_date", "pk"))
        years_out = []
        for t in years:
            can_open = (t.status in LIVE or t.status == Term.Status.CLOSED) if has_live else (t.pk in served_ids)
            years_out.append({
                "id": t.pk,
                "label": ay_label(t.label),
                "status": t.status,
                "is_this": t.pk == term.pk,
                "is_live": t.status in LIVE,
                "can_open": can_open,
                "dates": f"{t.start_date:%-d %b %Y} to {t.end_date:%-d %b %Y}",
            })

        context.update(
            ay=ay_label(term.label),
            recent_events=glimpse,
            today=today,
            next_plan=plan,
            founder=org.created_by,
            can_edit_org=access.is_executive and access.is_open,
            counts={
                "members": seats.values("user_id").distinct().count(),
                "committees": Committee.objects.filter(organization=org, is_active=True).count(),
                "events": events.count(),
                "suppliers": Supplier.objects.filter(organization=org).count(),
                "notes": HandoverNote.objects.filter(organization=org, term=term).count(),
            },
            years=years_out,
            active_page="organization_detail",
        )
        return context
