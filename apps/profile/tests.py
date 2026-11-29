from django.test import TestCase
from django.urls import reverse

from apps.accounts.models import HandoverNote
from apps.shared.testing import make_org


class ProfileTests(TestCase):
    def setUp(self):
        self.org, self.term, self.user = make_org()
        HandoverNote.objects.create(
            organization=self.org,
            term=self.term,
            author=self.user,
            scope=HandoverNote.Scope.ORGANIZATION,
            content="Transition note.",
        )

    def test_profile_shows_real_stats(self):
        self.client.force_login(self.user)
        resp = self.client.get(reverse("profile"))
        self.assertEqual(resp.status_code, 200)
        stats = {s["label"]: s["value"] for s in resp.context["profile_stats"]}
        self.assertEqual(stats["Handover notes"], 1)
        self.assertEqual(stats["Suppliers rated"], 0)
        self.assertEqual(resp.context["organization_count"], 1)

    def test_profile_persists_extended_fields_and_deduplicates_org_count(self):
        from datetime import date
        from apps.accounts.models import Membership, Supplier, SupplierRating, Term

        old_term = Term.objects.create(
            organization=self.org,
            label="2024-2025",
            start_date=date(2024, 6, 1),
            end_date=date(2025, 5, 31),
            status=Term.Status.CLOSED,
        )
        Membership.objects.create(
            user=self.user,
            organization=self.org,
            term=old_term,
            role=Membership.Role.MEMBER,
        )
        sup = Supplier.objects.create(organization=self.org, name="Print Shop", contact_info="0917-000-0000")
        SupplierRating.objects.create(supplier=sup, rated_by=self.user, score=5, comment="Fast")

        self.client.force_login(self.user)
        resp = self.client.post(
            reverse("profile"),
            {
                "first_name": "Ana",
                "last_name": "Reyes",
                "email": self.user.email,
                "course": "BSCS",
                "year_level": "3",
                "contact_number": "09171234567",
                "bio": "Logistics coordinator.",
            },
        )
        self.assertRedirects(resp, reverse("profile"))
        self.user.refresh_from_db()
        self.assertEqual(self.user.course, "BSCS")
        self.assertEqual(self.user.year_level, "3")
        self.assertEqual(self.user.contact_number, "09171234567")
        self.assertEqual(self.user.bio, "Logistics coordinator.")

        page = self.client.get(reverse("profile"))
        self.assertEqual(page.context["seat_count"], 2)
        self.assertEqual(page.context["organization_count"], 1)
        stats = {s["label"]: s["value"] for s in page.context["profile_stats"]}
        self.assertEqual(stats["Suppliers rated"], 1)

    def test_avatar_upload_persists_to_db_and_validates_bytes(self):
        from django.core.files.uploadedfile import SimpleUploadedFile

        self.client.force_login(self.user)
        bad = SimpleUploadedFile("bad.png", b"not-actually-png", content_type="image/png")
        r_bad = self.client.post(reverse("profile_avatar_save"), {"avatar": bad})
        self.assertEqual(r_bad.status_code, 400)

        good_png = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"
        good = SimpleUploadedFile("avatar.png", good_png, content_type="image/png")
        r_ok = self.client.post(reverse("profile_avatar_save"), {"avatar": good})
        self.assertEqual(r_ok.status_code, 200)
        self.user.refresh_from_db()
        self.assertTrue(self.user.avatar_url.startswith("data:image/png;base64,"))

        r_rm = self.client.post(reverse("profile_avatar_remove"))
        self.assertEqual(r_rm.status_code, 200)
        self.user.refresh_from_db()
        self.assertEqual(self.user.avatar_url, "")
