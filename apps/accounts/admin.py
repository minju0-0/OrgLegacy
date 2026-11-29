from django import forms
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import (
    Committee,
    Event,
    EventLog,
    HandoverNote,
    JoinCode,
    Membership,
    Notification,
    Organization,
    Supplier,
    SupplierRating,
    Term,
    TermPlan,
    TermSignOff,
    User,
    UserSession,
)


@admin.register(User)
class CustomUserAdmin(UserAdmin):
    list_display = ["username", "email", "first_name", "last_name", "course", "year_level", "is_staff"]
    fieldsets = UserAdmin.fieldsets + (
        ("Student profile", {"fields": ("course", "year_level", "contact_number", "bio")}),
    )


class MembershipAdminForm(forms.ModelForm):
    """Emergency recovery rule (Plan §4.6): assigning a replacement Executive in Admin requires an appointment note."""

    class Meta:
        model = Membership
        fields = "__all__"

    def clean(self):
        cleaned = super().clean()
        role = cleaned.get("role")
        note = (cleaned.get("appointment_note") or "").strip()
        if role == Membership.Role.EXECUTIVE and not note:
            self.add_error(
                "appointment_note",
                "An appointment note is required when assigning an Executive via Django Admin.",
            )
        cleaned["appointment_note"] = note
        return cleaned


@admin.register(Membership)
class MembershipAdmin(admin.ModelAdmin):
    form = MembershipAdminForm
    list_display = ["user", "organization", "term", "role", "committee", "title", "appointment_note", "created_at"]
    list_filter = ["role", "term__status", "organization"]
    search_fields = ["user__username", "user__email", "organization__name", "appointment_note"]


@admin.register(Organization)
class OrganizationAdmin(admin.ModelAdmin):
    list_display = ["name", "acronym", "created_by", "created_at"]
    search_fields = ["name", "acronym"]


@admin.register(Committee)
class CommitteeAdmin(admin.ModelAdmin):
    list_display = ["name", "organization", "is_active"]
    list_filter = ["is_active", "organization"]
    search_fields = ["name", "organization__name"]


@admin.register(Term)
class TermAdmin(admin.ModelAdmin):
    list_display = ["label", "organization", "status", "start_date", "end_date"]
    list_filter = ["status", "organization"]


@admin.register(TermPlan)
class TermPlanAdmin(admin.ModelAdmin):
    list_display = ["label", "term", "start_date", "end_date", "created_by", "updated_at"]
    filter_horizontal = ["nominees"]


@admin.register(JoinCode)
class JoinCodeAdmin(admin.ModelAdmin):
    list_display = ["code", "organization", "role", "committee", "uses_count", "max_uses", "expires_at", "revoked_at"]
    list_filter = ["role", "organization"]
    search_fields = ["code", "organization__name"]


@admin.register(Event)
class EventAdmin(admin.ModelAdmin):
    list_display = ["title", "organization", "term", "date", "committee", "budget"]
    list_filter = ["organization", "term"]
    search_fields = ["title", "description"]


@admin.register(EventLog)
class EventLogAdmin(admin.ModelAdmin):
    list_display = ["event", "author", "created_at"]
    search_fields = ["what_happened", "challenges_lessons"]


@admin.register(Supplier)
class SupplierAdmin(admin.ModelAdmin):
    list_display = ["name", "organization"]
    list_filter = ["organization"]
    search_fields = ["name", "contact_info"]


@admin.register(SupplierRating)
class SupplierRatingAdmin(admin.ModelAdmin):
    list_display = ["supplier", "rated_by", "score"]
    list_filter = ["score"]


@admin.register(HandoverNote)
class HandoverNoteAdmin(admin.ModelAdmin):
    list_display = ["organization", "term", "scope", "committee", "author", "created_at"]
    list_filter = ["scope", "organization"]


@admin.register(TermSignOff)
class TermSignOffAdmin(admin.ModelAdmin):
    list_display = ["term", "executive", "decision", "submitted_at"]
    list_filter = ["decision"]


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ["recipient", "organization_name", "message", "read", "created_at"]
    list_filter = ["read"]


@admin.register(UserSession)
class UserSessionAdmin(admin.ModelAdmin):
    list_display = ["user", "device", "kind", "place", "last_active"]
    list_filter = ["kind"]
    search_fields = ["user__username", "device", "place"]
