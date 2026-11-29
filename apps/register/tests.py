from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from apps.shared.testing import make_user

User = get_user_model()


class RegisterTests(TestCase):
    def test_register_creates_user_with_lowercased_email(self):
        get_resp = self.client.get(reverse("register"))
        self.assertEqual(get_resp.status_code, 200)

        post_resp = self.client.post(
            reverse("register"),
            {
                "first_name": "Marco",
                "last_name": "Santos",
                "username": "msantos",
                "email": "Marco.Santos@Example.EDU.PH",
                "password1": "Str0ng!Pass2026",
                "password2": "Str0ng!Pass2026",
            },
        )
        self.assertRedirects(post_resp, reverse("login"))
        user = User.objects.get(username="msantos")
        self.assertEqual(user.email, "marco.santos@example.edu.ph")

    def test_duplicate_email_is_rejected_case_insensitively(self):
        make_user("dup")
        resp = self.client.post(
            reverse("register"),
            {
                "first_name": "Dup",
                "last_name": "User",
                "username": "dup2",
                "email": "DUP@example.edu.ph",
                "password1": "Str0ng!Pass2026",
                "password2": "Str0ng!Pass2026",
            },
        )
        self.assertEqual(resp.status_code, 200)
        self.assertIn("email", resp.context["form"].errors)
        self.assertFalse(User.objects.filter(username="dup2").exists())

    def test_authenticated_user_redirects_away_from_register(self):
        user = make_user("already")
        self.client.force_login(user)
        resp = self.client.get(reverse("register"))
        self.assertRedirects(resp, reverse("home"))
