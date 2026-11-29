"""Collective Executive Sign-Off & Term Succession (Phase 6).

Protocol:
1. Preparation: Outgoing officers submit Handover Notes and set up Next A.Y. Plan (including incoming Executive nominees).
2. Initiation: An Executive opens sign-off, setting Term.status = PENDING_SIGNOFF.
3. Consensus: Every active Executive reviews transition records and nominee slate and casts a vote (APPROVED or CHANGES_REQUESTED).
4. If CHANGES_REQUESTED: Term reverts to ACTIVE, prior votes clear, and officers are notified to revise.
5. Unanimous APPROVAL: The current term is CLOSED, the planned Term is activated as the new ACTIVE term,
   and the nominated incoming Executives receive EXECUTIVE seats in the new term.
"""
from django.contrib import messages
from django.db import transaction
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views import View
from django.views.generic import TemplateView

from apps.accounts.models import (
    HandoverNote,
    Membership,
    Term,
    TermPlan,
    TermSignOff,
)
from apps.shared.notify import notify
from apps.shared.permissions import EXECUTIVE, OrgRoleRequiredMixin, org_nav
from apps.shared.selectors import ay_label


def base_context(access, **extra):
    context = {
        "access": access,
        "organization": access.organization,
        "term": access.term,
        "ay": ay_label(access.term.label),
        "org_nav": org_nav(access),
        "active_page": "signoff_page",
    }
    context.update(extra)
    return context


class SignOffOverview(OrgRoleRequiredMixin, TemplateView):
    template_name = "signoffs/signoff.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        access = self.access
        term = access.term
        org = access.organization

        plan = TermPlan.objects.filter(term=term).prefetch_related("nominees").first()
        notes_count = HandoverNote.objects.filter(term=term).count()
        notes_org = HandoverNote.objects.filter(
            term=term, scope=HandoverNote.Scope.ORGANIZATION
        ).count()
        notes_comm = HandoverNote.objects.filter(
            term=term, scope=HandoverNote.Scope.COMMITTEE
        ).count()

        exec_memberships = list(
            Membership.objects.filter(organization=org, term=term, role=EXECUTIVE)
            .select_related("user")
            .order_by("created_at")
        )
        active_exec_users = [m.user for m in exec_memberships]

        nominees = []
        if plan:
            active_member_ids = set(
                Membership.objects.filter(organization=org, term=term).values_list("user_id", flat=True)
            )
            nominees = [
                u for u in plan.nominees.order_by("first_name", "last_name", "username")
                if u.pk in active_member_ids
            ] or active_exec_users

        sign_offs = {
            s.executive_id: s
            for s in TermSignOff.objects.filter(term=term).select_related("executive")
        }

        exec_status_list = []
        for u in active_exec_users:
            vote = sign_offs.get(u.pk)
            exec_status_list.append(
                {
                    "user": u,
                    "has_voted": vote is not None,
                    "decision": vote.decision if vote else "PENDING",
                    "feedback": vote.feedback if vote else "",
                    "submitted_at": vote.submitted_at if vote else None,
                    "is_me": u.pk == self.request.user.pk,
                }
            )

        my_vote = sign_offs.get(self.request.user.pk)
        can_initiate = (
            access.is_open
            and access.is_executive
            and term.status == Term.Status.ACTIVE
            and plan is not None
        )
        can_vote = not access.viewing_archive and access.is_executive and term.status == Term.Status.PENDING_SIGNOFF

        approved_count = sum(1 for e in exec_status_list if e["decision"] == "APPROVED")
        total_execs = len(exec_status_list)

        context.update(
            base_context(
                access,
                plan=plan,
                nominees=nominees,
                notes_count=notes_count,
                notes_org=notes_org,
                notes_comm=notes_comm,
                exec_status_list=exec_status_list,
                my_vote=my_vote,
                can_initiate=can_initiate,
                can_vote=can_vote,
                approved_count=approved_count,
                total_execs=total_execs,
            )
        )
        return context


class SignOffInitiate(OrgRoleRequiredMixin, View):
    allowed_roles = (EXECUTIVE,)
    require_open_term = True

    def post(self, request, org_id):
        access = self.access
        term = access.term
        org = access.organization

        plan = TermPlan.objects.filter(term=term).first()
        if not plan:
            messages.error(
                request,
                "You must set up the next A.Y. in 'Next A.Y.' before initiating sign-off.",
            )
            return redirect(reverse("signoff_page", args=[org.pk]))

        with transaction.atomic():
            term.status = Term.Status.PENDING_SIGNOFF
            term.save(update_fields=["status"])
            TermSignOff.objects.filter(term=term).delete()

        others = [
            m.user
            for m in Membership.objects.filter(
                organization=org, term=term, role=EXECUTIVE
            ).exclude(user=request.user).select_related("user")
        ]
        who = request.user.get_full_name() or request.user.username
        notify(
            others,
            f"{who} opened the executive sign-off for {org.name}. Please review transition notes and vote.",
            reverse("signoff_page", args=[org.pk]),
            org=org.acronym or org.name,
            pref_key="approval_requested",
        )
        messages.success(
            request,
            "Executive sign-off is open. Review all handover documents and cast your decision.",
        )
        return redirect(reverse("signoff_page", args=[org.pk]))


class SignOffVote(OrgRoleRequiredMixin, View):
    allowed_roles = (EXECUTIVE,)

    def post(self, request, org_id):
        access = self.access
        term = access.term
        org = access.organization
        org_short = org.acronym or org.name

        if access.viewing_archive or term.status != Term.Status.PENDING_SIGNOFF:
            messages.error(request, "This A.Y. is not currently awaiting sign-off votes.")
            return redirect(reverse("signoff_page", args=[org.pk]))

        decision = request.POST.get("decision", "").strip()
        feedback = request.POST.get("feedback", "").strip()

        if decision not in (TermSignOff.Decision.APPROVED, TermSignOff.Decision.CHANGES_REQUESTED):
            messages.error(request, "Choose whether to approve or request changes.")
            return redirect(reverse("signoff_page", args=[org.pk]))

        if decision == TermSignOff.Decision.CHANGES_REQUESTED:
            if not feedback:
                messages.error(request, "Provide specific feedback when requesting changes.")
                return redirect(reverse("signoff_page", args=[org.pk]))

            with transaction.atomic():
                TermSignOff.objects.update_or_create(
                    term=term,
                    executive=request.user,
                    defaults={"decision": decision, "feedback": feedback},
                )
                term.status = Term.Status.ACTIVE
                term.save(update_fields=["status"])
                TermSignOff.objects.filter(term=term).delete()

            others = [
                m.user
                for m in Membership.objects.filter(
                    organization=org, term=term, role=EXECUTIVE
                ).exclude(user=request.user).select_related("user")
            ]
            who = request.user.get_full_name() or request.user.username
            notify(
                others,
                f"{who} requested changes on {org.name}'s transition: {feedback}",
                reverse("signoff_page", args=[org.pk]),
                org=org_short,
                pref_key="approval_requested",
            )
            messages.info(
                request,
                f"Changes requested: '{feedback}'. The term has returned to Active status for revisions.",
            )
            return redirect(reverse("signoff_page", args=[org.pk]))

        # Decision is APPROVED
        with transaction.atomic():
            locked_term = Term.objects.select_for_update().get(pk=term.pk)
            if locked_term.status != Term.Status.PENDING_SIGNOFF:
                messages.info(request, "This A.Y. is no longer awaiting sign-off.")
                return redirect(reverse("signoff_page", args=[org.pk]))

            TermSignOff.objects.update_or_create(
                term=locked_term,
                executive=request.user,
                defaults={"decision": decision, "feedback": feedback},
            )

            active_exec_ids = set(
                Membership.objects.filter(organization=org, term=locked_term, role=EXECUTIVE).values_list(
                    "user_id", flat=True
                )
            )
            approved_ids = set(
                TermSignOff.objects.filter(
                    term=locked_term, decision=TermSignOff.Decision.APPROVED
                ).values_list("executive_id", flat=True)
            )

            if active_exec_ids and active_exec_ids.issubset(approved_ids):
                locked_term.status = Term.Status.CLOSED
                locked_term.save(update_fields=["status"])

                plan = TermPlan.objects.prefetch_related("nominees").get(term=locked_term)
                active_member_ids = set(
                    Membership.objects.filter(organization=org, term=locked_term).values_list("user_id", flat=True)
                )
                nominee_users = [u for u in plan.nominees.all() if u.pk in active_member_ids]
                incoming_execs = nominee_users if nominee_users else list(
                    m.user for m in Membership.objects.filter(organization=org, term=locked_term, role=EXECUTIVE).select_related("user")
                )

                new_term = Term.objects.create(
                    organization=org,
                    label=plan.label,
                    start_date=plan.start_date,
                    end_date=plan.end_date,
                    status=Term.Status.ACTIVE,
                )

                seen_exec_ids = set()
                for exec_user in incoming_execs:
                    if exec_user.pk in seen_exec_ids:
                        continue
                    seen_exec_ids.add(exec_user.pk)
                    Membership.objects.create(
                        user=exec_user,
                        organization=org,
                        term=new_term,
                        role=Membership.Role.EXECUTIVE,
                        valid_from=new_term.start_date,
                        valid_until=new_term.end_date,
                        appointment_note=f"Appointed in {locked_term.label} handover approval",
                    )

                plan.delete()

                all_members = {
                    m.user_id: m.user
                    for m in Membership.objects.filter(
                        organization=org, term=locked_term
                    ).select_related("user")
                }
                for exec_user in incoming_execs:
                    all_members.setdefault(exec_user.pk, exec_user)
                notify(
                    list(all_members.values()),
                    f"Transition complete for {org.name}! {new_term.label} is now active.",
                    reverse("organization_detail", args=[org.pk]),
                    org=org_short,
                    pref_key="approval_result",
                )
                messages.success(
                    request,
                    f"Consensus achieved! {locked_term.label} is officially closed and {new_term.label} is now live.",
                )
                return redirect(reverse("organization_detail", args=[org.pk]))

        messages.success(
            request,
            "Your approval was recorded. Waiting for all active Executives to approve.",
        )
        return redirect(reverse("signoff_page", args=[org.pk]))


class SignOffCancel(OrgRoleRequiredMixin, View):
    allowed_roles = (EXECUTIVE,)

    def post(self, request, org_id):
        access = self.access
        term = access.term
        org = access.organization

        if not access.viewing_archive and term.status == Term.Status.PENDING_SIGNOFF:
            with transaction.atomic():
                term.status = Term.Status.ACTIVE
                term.save(update_fields=["status"])
                TermSignOff.objects.filter(term=term).delete()
            messages.info(request, "Sign-off was cancelled. The term is back to Active status.")

        return redirect(reverse("signoff_page", args=[org.pk]))
