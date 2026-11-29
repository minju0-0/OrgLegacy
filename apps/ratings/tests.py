from datetime import date

from django.test import TestCase
from django.urls import reverse

from apps.accounts.models import Supplier, SupplierRating, Term
from apps.shared.testing import make_org, make_user


class RatingsTests(TestCase):
    def setUp(self):
        self.org, self.term, self.user = make_org()
        self.supplier_a = Supplier.objects.create(
            organization=self.org,
            name="Apex Audio",
            contact_info="0917-111-1111",
        )
        self.supplier_b = Supplier.objects.create(
            organization=self.org,
            name="Bayanihan Catering",
            contact_info="0917-222-2222",
        )

    def test_rate_supplier_validates_and_replaces_existing_rating(self):
        self.client.force_login(self.user)
        url = reverse("rating_submit", args=[self.org.pk, self.supplier_a.pk])
        detail = reverse("supplier_detail", args=[self.org.pk, self.supplier_a.pk])

        # Out-of-range score is rejected without saving
        r_bad = self.client.post(url, {"score": "6", "comment": "Too high"})
        self.assertRedirects(r_bad, detail)
        self.assertEqual(SupplierRating.objects.count(), 0)

        # Too-long comment is rejected
        r_long = self.client.post(url, {"score": "4", "comment": "x" * 1001})
        self.assertRedirects(r_long, detail)
        self.assertEqual(SupplierRating.objects.count(), 0)

        # Valid score saves rating
        r_ok = self.client.post(url, {"score": "4", "comment": "Reliable crew."})
        self.assertRedirects(r_ok, detail)
        rating = SupplierRating.objects.get(supplier=self.supplier_a, rated_by=self.user)
        self.assertEqual(rating.score, 4)
        self.assertEqual(rating.comment, "Reliable crew.")

        # Re-rating updates the same row rather than adding a second one
        r_upd = self.client.post(url, {"score": "5", "comment": "Even better this time."})
        self.assertRedirects(r_upd, detail)
        self.assertEqual(SupplierRating.objects.filter(supplier=self.supplier_a, rated_by=self.user).count(), 1)
        rating.refresh_from_db()
        self.assertEqual(rating.score, 5)
        self.assertEqual(rating.comment, "Even better this time.")

    def test_ratings_overview_and_unrated_subquery_pages(self):
        other = make_user("rater2")
        SupplierRating.objects.create(supplier=self.supplier_a, rated_by=other, score=5, comment="Great")
        self.client.force_login(self.user)

        overview = self.client.get(reverse("ratings_overview", args=[self.org.pk]))
        self.assertEqual(overview.status_code, 200)
        self.assertContains(overview, "Apex Audio")

        unrated = self.client.get(reverse("suppliers_unrated", args=[self.org.pk]))
        self.assertEqual(unrated.status_code, 200)
        self.assertNotContains(unrated, "Apex Audio")
        self.assertContains(unrated, "Bayanihan Catering")

    def test_closed_term_cannot_submit_rating(self):
        self.term.status = Term.Status.CLOSED
        self.term.save(update_fields=["status"])

        self.client.force_login(self.user)
        url = reverse("rating_submit", args=[self.org.pk, self.supplier_a.pk])
        resp = self.client.post(url, {"score": "5", "comment": "Late rating"})
        self.assertRedirects(resp, reverse("organization_detail", args=[self.org.pk]))
        self.assertEqual(SupplierRating.objects.count(), 0)
