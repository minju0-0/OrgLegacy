from django.test import TestCase
from django.urls import reverse


class LandingTests(TestCase):
    def test_landing_page_renders(self):
        resp = self.client.get(reverse("landing"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "OrgLegacy")
