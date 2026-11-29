from datetime import date

from django.db import IntegrityError, transaction
from django.test import TestCase

from apps.accounts.admin import MembershipAdminForm
from apps.accounts.models import Committee, Membership, Supplier, SupplierRating, Term
from apps.shared.testing import make_org, make_user


class AccountModelConstraintsAndAdminTests(TestCase):
    def setUp(self):
        self.org, self.term, self.executive = make_org()

    def test_term_end_date_must_follow_start_date(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Term.objects.create(
                    organization=self.org,
                    label="2027-2028",
                    start_date=date(2027, 6, 1),
                    end_date=date(2027, 6, 1),
                    status=Term.Status.ACTIVE,
                )

    def test_supplier_rating_unique_and_score_bounds(self):
        supplier = Supplier.objects.create(organization=self.org, name="Copy Hub", contact_info="0917-000-0000")
        SupplierRating.objects.create(supplier=supplier, rated_by=self.executive, score=5, comment="Nice")

        # Duplicate rating by same user for same supplier fails at DB level
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                SupplierRating.objects.create(supplier=supplier, rated_by=self.executive, score=4)

        other = make_user("other_rater")
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                SupplierRating.objects.create(supplier=supplier, rated_by=other, score=6)

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                SupplierRating.objects.create(supplier=supplier, rated_by=other, score=0)

    def test_cross_committee_member_seat_uniqueness_enforced(self):
        member = make_user("mem_dup")
        Membership.objects.create(
            user=member,
            organization=self.org,
            term=self.term,
            role=Membership.Role.MEMBER,
            committee=None,
        )
        # Second cross-committee MEMBER seat (committee=None) in same org & term is blocked
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Membership.objects.create(
                    user=member,
                    organization=self.org,
                    term=self.term,
                    role=Membership.Role.MEMBER,
                    committee=None,
                )

        # Committee-scoped MEMBER seats in different committees remain allowed
        fin = Committee.objects.create(organization=self.org, name="Finance")
        pub = Committee.objects.create(organization=self.org, name="Publicity")
        Membership.objects.create(
            user=member, organization=self.org, term=self.term, role=Membership.Role.MEMBER, committee=fin
        )
        Membership.objects.create(
            user=member, organization=self.org, term=self.term, role=Membership.Role.MEMBER, committee=pub
        )

    def test_membership_admin_form_requires_appointment_note_for_executive(self):
        candidate = make_user("emergency_exec")
        invalid_form = MembershipAdminForm(
            data={
                "user": candidate.pk,
                "organization": self.org.pk,
                "term": self.term.pk,
                "role": Membership.Role.EXECUTIVE,
                "title": "President",
                "appointment_note": "   ",
            }
        )
        self.assertFalse(invalid_form.is_valid())
        self.assertIn("appointment_note", invalid_form.errors)

        valid_form = MembershipAdminForm(
            data={
                "user": candidate.pk,
                "organization": self.org.pk,
                "term": self.term.pk,
                "role": Membership.Role.EXECUTIVE,
                "title": "President",
                "appointment_note": "Appointed by OSA after prior Executive graduation.",
            }
        )
        self.assertTrue(valid_form.is_valid(), valid_form.errors)
