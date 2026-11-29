"""Write a bell notification (and optional email). Any slice can call this; only notifications reads them back."""
from django.conf import settings
from django.core.mail import send_mail

from apps.accounts.models import Notification
from apps.settings.preferences import pref_enabled


def notify(recipients, message, link="", *, org="", pref_key=None, email_subject=None):
    """Create in-app Notifications and send emails according to each recipient's saved preferences."""
    seen = set()
    rows = []
    email_targets = []
    for r in recipients:
        if r is None or r.pk in seen:
            continue
        seen.add(r.pk)
        if pref_key is None or pref_enabled(r, pref_key, "in_app"):
            rows.append(
                Notification(
                    recipient=r,
                    organization_name=(org or "")[:150],
                    message=message[:255],
                    link=link[:255],
                )
            )
        if pref_key and getattr(r, "email", "") and pref_enabled(r, pref_key, "email"):
            email_targets.append(r.email)

    if rows:
        Notification.objects.bulk_create(rows)

    if email_targets:
        subject = email_subject or (f"OrgLegacy ({org})" if org else "OrgLegacy notification")
        body = f"{message}\n\nOpen OrgLegacy: {link}" if link else message
        send_mail(
            subject,
            body,
            getattr(settings, "DEFAULT_FROM_EMAIL", "noreply@orglegacy.local"),
            email_targets,
            fail_silently=True,
        )
