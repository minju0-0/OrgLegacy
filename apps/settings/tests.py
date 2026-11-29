from django.test import TestCase
from django.urls import reverse

from apps.shared.testing import make_org


class SettingsTests(TestCase):
    def setUp(self):
        self.org, self.term, self.user = make_org()

    def test_save_notification_preferences_and_export_data(self):
        self.client.force_login(self.user)
        r1 = self.client.post(
            reverse("settings_save_notifications"),
            {"prefs": {"approval_requested": {"in_app": True, "email": False}}},
            content_type="application/json",
            headers={"Accept": "application/json"},
        )
        self.assertEqual(r1.status_code, 200)

        r2 = self.client.post(
            reverse("settings_export"),
            {},
            content_type="application/json",
            headers={"Accept": "application/json"},
        )
        self.assertEqual(r2.status_code, 200)
        dl_url = r2.json()["url"]

        r3 = self.client.get(dl_url)
        self.assertEqual(r3.status_code, 200)
        self.assertEqual(r3["Content-Type"], "application/json")

        self.user.refresh_from_db()
        self.assertFalse(self.user.notification_prefs["approval_requested"]["email"])
        exported = r3.json()
        self.assertEqual(exported["account"]["username"], self.user.username)
        self.assertIn("course", exported["account"])
        self.assertEqual(exported["notification_preferences"], self.user.notification_prefs)

    def test_sessions_list_and_remote_sign_out(self):
        from importlib import import_module
        from django.conf import settings as dj_settings
        from django.contrib.sessions.models import Session
        from apps.accounts.models import UserSession

        self.user.set_password("StrongPass123!")
        self.user.save()
        self.client.force_login(self.user)

        engine = import_module(dj_settings.SESSION_ENGINE)
        store = engine.SessionStore()
        store["_auth_user_id"] = str(self.user.pk)
        store.save()
        other_sess = UserSession.objects.create(
            user=self.user,
            session_key=store.session_key,
            device="Firefox · Windows",
            kind="desktop",
        )

        page = self.client.get(reverse("settings"))
        self.assertEqual(page.status_code, 200)
        sessions = page.context["sessions"]
        self.assertEqual(len(sessions), 2)
        current_id = next(s["id"] for s in sessions if s["current"])

        r_self = self.client.post(reverse("settings_sign_out_session", args=[current_id]))
        self.assertEqual(r_self.status_code, 400)

        r_other = self.client.post(reverse("settings_sign_out_session", args=[other_sess.pk]))
        self.assertEqual(r_other.status_code, 200)
        self.assertFalse(UserSession.objects.filter(pk=other_sess.pk).exists())
        self.assertFalse(Session.objects.filter(session_key=store.session_key).exists())

        store2 = engine.SessionStore()
        store2["_auth_user_id"] = str(self.user.pk)
        store2.save()
        UserSession.objects.create(
            user=self.user,
            session_key=store2.session_key,
            device="Safari · iPhone",
            kind="mobile",
        )
        r_all = self.client.post(reverse("settings_sign_out_all"))
        self.assertEqual(r_all.status_code, 200)
        self.assertEqual(r_all.json()["signed_out_count"], 1)
        self.assertFalse(Session.objects.filter(session_key=store2.session_key).exists())
