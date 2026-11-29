"""Members: who holds a seat this A.Y., setting officer titles, leaving, and removing someone.

Joining is the `join` slice (a seat is only ever created from a join code, or at founding and term succession).
This slice owns the roster, member titles, and the two ways a seat ends. Both end only the seat in the live A.Y.:
seats in closed A.Y.s are archived records and are never deleted.
"""
from django.contrib import messages
from django.db import transaction
from django.db.models import Case, IntegerField, Q, Value, When
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views import View
from django.views.generic import TemplateView

from apps.accounts.models import Membership, Term, TermPlan, TermSignOff
from apps.shared.http import fail, wants_json
from apps.shared.notify import notify
from apps.shared.permissions import EXECUTIVE, OrgRoleRequiredMixin
from apps.shared.selectors import ay_label
from apps.shared.volunteering import release_volunteer


class MemberList(OrgRoleRequiredMixin, TemplateView):
    template_name = "members/members.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        access = self.access
        order = Case(When(role="EXECUTIVE", then=Value(0)), When(role="COMMITTEE_HEAD", then=Value(1)),
                     default=Value(2), output_field=IntegerField())
        seats = (Membership.objects.filter(organization=access.organization, term=access.term)
                 .select_related("user", "committee").annotate(rank=order)
                 .order_by("rank", "committee__name", "user__first_name", "user__username"))
        others_exec = Membership.objects.filter(organization=access.organization, term=access.term,
                                                role=EXECUTIVE).exclude(user=self.request.user).exists()
        context.update(
            ay=ay_label(access.term.label), seats=seats, active_page="member_list",
            can_remove=access.is_executive and access.is_open,
            can_edit_titles=access.is_executive and access.is_open,
            can_leave=not access.viewing_archive and access.term.status in (Term.Status.ACTIVE, Term.Status.PENDING_SIGNOFF),
            sole_executive=access.is_executive and not others_exec,
            headcount=len({s.user_id for s in seats}),
        )
        return context


class MemberTitleView(OrgRoleRequiredMixin, View):
    """An Executive updates an officer or member's seat title (e.g., Treasurer) in the ACTIVE A.Y."""
    allowed_roles = (EXECUTIVE,)
    require_open_term = True

    def post(self, request, org_id, membership_id):
        access = self.access
        seat = get_object_or_404(
            Membership.objects.select_related("user"),
            pk=membership_id,
            organization=access.organization,
            term=access.term,
        )
        back = redirect(reverse("member_list", args=[access.organization.pk]))
        title = " ".join((request.POST.get("title") or "").split())
        if len(title) > 100:
            messages.error(request, "Keep the title under 100 characters.")
            return back
        seat.title = title
        seat.save(update_fields=["title"])
        who = seat.user.get_full_name() or seat.user.username
        if title:
            messages.success(request, f"{who} is now titled {title}.")
        else:
            messages.success(request, f"Cleared the title for {who}.")
        return back


class LeaveView(OrgRoleRequiredMixin, View):
    """Home hook org:leave-confirm (JSON) and the Leave button on the roster (form post). Ends your seats in the live A.Y."""
    json = False

    def dispatch(self, request, *args, **kwargs):
        self.json = wants_json(request)
        return super().dispatch(request, *args, **kwargs)

    def post(self, request, org_id):
        access = self.access
        if access.term.status not in (Term.Status.ACTIVE, Term.Status.PENDING_SIGNOFF):
            return self.stop("Your seat in this organization is in a closed A.Y., which stays on the record. There is nothing to leave.", 409)
        if access.is_executive and not Membership.objects.filter(
                organization=access.organization, term=access.term, role=EXECUTIVE).exclude(user=request.user).exists():
            return self.stop("You are the only Executive. An organization cannot be left without one, so hand over before you leave.", 409)

        name = access.organization.name
        org_short = access.organization.acronym or name
        who = request.user.get_full_name() or request.user.username
        reopened_signoff = False

        with transaction.atomic():
            mine = Membership.objects.filter(user=request.user, organization=access.organization, term=access.term)
            committees = [m.committee_id for m in mine if m.committee_id]
            told = (Membership.objects.filter(organization=access.organization, term=access.term)
                    .filter(Q(role=EXECUTIVE) | Q(role=Membership.Role.COMMITTEE_HEAD, committee_id__in=committees))
                    .exclude(user=request.user).select_related("user"))
            officers = list({m.user_id: m.user for m in told}.values())
            remaining_execs = list({
                m.user_id: m.user
                for m in Membership.objects.filter(
                    organization=access.organization, term=access.term, role=EXECUTIVE
                ).exclude(user=request.user).select_related("user")
            }.values())
            was_exec_during_signoff = access.is_executive and access.term.status == Term.Status.PENDING_SIGNOFF
            mine.delete()
            plan = TermPlan.objects.filter(term=access.term).first()
            if plan:
                plan.nominees.remove(request.user)
            if was_exec_during_signoff:
                access.term.status = Term.Status.ACTIVE
                access.term.save(update_fields=["status"])
                TermSignOff.objects.filter(term=access.term).delete()
                reopened_signoff = True

        release_volunteer(request.user, access.organization, access.term)
        notify(
            officers,
            f"{who} left {name}.",
            reverse("member_list", args=[access.organization.pk]),
            org=org_short,
        )
        if reopened_signoff and remaining_execs:
            notify(
                remaining_execs,
                f"Handover approval for {name} returned to Active because {who} left.",
                reverse("signoff_page", args=[access.organization.pk]),
                org=org_short,
                pref_key="approval_requested",
            )

        messages.success(request, f"You left {name}. To come back you will need a new join code.")
        if self.json:
            return JsonResponse({"url": reverse("home")})
        return redirect("home")

    def stop(self, message, status):
        if self.json:
            return fail(message, status)
        messages.error(self.request, message)
        return redirect(reverse("member_list", args=[self.access.organization.pk]))


class RemoveView(OrgRoleRequiredMixin, View):
    """An Executive removes someone's seat in the ACTIVE A.Y. This is how a leaked join code is cleaned up."""
    allowed_roles = (EXECUTIVE,)
    require_open_term = True

    def post(self, request, org_id, membership_id):
        access = self.access
        seat = get_object_or_404(Membership.objects.select_related("user"), pk=membership_id,
                                 organization=access.organization, term=access.term)
        back = redirect(reverse("member_list", args=[access.organization.pk]))
        if seat.user_id == request.user.pk:
            messages.error(request, "Use Leave organization to end your own seat.")
            return back
        if seat.role == EXECUTIVE:
            messages.error(request, "Executives cannot be removed here. Executive seats change only when an A.Y. is handed over.")
            return back

        who = seat.user.get_full_name() or seat.user.username
        user, org = seat.user, access.organization
        with transaction.atomic():
            seat.delete()
            has_other_seat = Membership.objects.filter(user=user, organization=org, term=access.term).exists()
            if not has_other_seat:
                plan = TermPlan.objects.filter(term=access.term).first()
                if plan:
                    plan.nominees.remove(user)
        release_volunteer(user, org, access.term)
        if not has_other_seat:
            notify(
                [user],
                f"You were removed from {org.name}.",
                reverse("home"),
                org=org.acronym or org.name,
                pref_key="role_changed",
            )
        messages.success(request, f"{who} was removed from {org.name}.")
        return back
