import re

from django.core import mail
from django.test import TestCase
from django.urls import reverse

from apps.accounts.models import UserSession
from apps.shared.testing import make_user


class LoginAndPasswordResetTests(TestCase):
    def setUp(self):
        self.user = make_user("student1")
        self.user.set_password("OldPass123!")
        self.user.save()

    def test_login_creates_user_session_and_logout_clears_it(self):
        resp = self.client.post(
            reverse("login"),
            {"username": "student1", "password": "OldPass123!"},
        )
        self.assertRedirects(resp, reverse("home"))
        self.assertEqual(UserSession.objects.filter(user=self.user).count(), 1)

        out = self.client.post(reverse("logout"))
        self.assertRedirects(out, reverse("login"))
        self.assertEqual(UserSession.objects.filter(user=self.user).count(), 0)

    def test_password_reset_end_to_end(self):
        mail.outbox.clear()
        r_req = self.client.post(reverse("password_reset"), {"email": "student1@example.edu.ph"})
        self.assertRedirects(r_req, reverse("password_reset_done"))
        self.assertEqual(len(mail.outbox), 1)

        body = mail.outbox[0].body
        match = re.search(r"https?://[^/]+(/login/reset/[^\s]+)", body)
        self.assertIsNotNone(match, f"Reset URL not found in email body:\n{body}")
        reset_path = match.group(1)

        r_confirm_get = self.client.get(reset_path, follow=True)
        self.assertEqual(r_confirm_get.status_code, 200)
        final_url = r_confirm_get.redirect_chain[-1][0] if r_confirm_get.redirect_chain else reset_path

        r_confirm_post = self.client.post(
            final_url,
            {"new_password1": "BrandNewPass456!", "new_password2": "BrandNewPass456!"},
        )
        self.assertRedirects(r_confirm_post, reverse("password_reset_complete"))

        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("BrandNewPass456!"))
