from django.core import mail
from django.test import TestCase
from django.urls import reverse

from apps.accounts.models import Notification
from apps.shared.notify import notify
from apps.shared.testing import make_org, make_user


class NotificationTests(TestCase):
    def setUp(self):
        self.org, self.term, self.exec_user = make_org()
        self.org.name = "CSS Guild"
        self.org.save(update_fields=["name"])
        self.member = make_user("notif_mem")

    def test_notify_deduplicates_stores_org_and_respects_preferences(self):
        mail.outbox.clear()
        self.member.notification_prefs = {
            "handover_received": {"in_app": False, "email": True},
        }
        self.member.save(update_fields=["notification_prefs"])

        # Passing the same recipient twice deduplicates both in-app and email
        notify(
            [self.member, self.member, self.exec_user],
            "New handover note recorded.",
            "/orgs/1/notes/",
            org=self.org.name,
            pref_key="handover_received",
        )

        self.assertEqual(Notification.objects.filter(recipient=self.member).count(), 0)
        self.assertEqual(Notification.objects.filter(recipient=self.exec_user).count(), 1)
        exec_notif = Notification.objects.get(recipient=self.exec_user)
        self.assertEqual(exec_notif.organization_name, "CSS Guild")
        # Both users received one email (member opted in, exec default email=True)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(sorted(mail.outbox[0].to), sorted([self.member.email, self.exec_user.email]))

    def test_notifications_all_and_read_all_endpoints(self):
        notify([self.member], "Welcome aboard", "/home/", org=self.org.name)
        notify([self.member], "Sign-off ready", "/home/", org=self.org.name)

        self.client.force_login(self.member)
        r_all = self.client.get(reverse("notifications_all"))
        self.assertEqual(r_all.status_code, 200)
        rows = r_all.json()["notifications"]
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["org"], "CSS Guild")
        self.assertTrue(all(r["unread"] for r in rows))

        r_read = self.client.post(reverse("notifications_read_all"))
        self.assertEqual(r_read.status_code, 200)
        self.assertEqual(r_read.json()["marked"], 2)
        self.assertEqual(Notification.objects.filter(recipient=self.member, read=False).count(), 0)
