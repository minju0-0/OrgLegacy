from django import forms
from django.contrib.auth import get_user_model

User = get_user_model()

YEAR_LEVEL_CHOICES = [
    ("", "Select year level"),
    ("1", "1st year"),
    ("2", "2nd year"),
    ("3", "3rd year"),
    ("4", "4th year"),
    ("5", "5th year or higher"),
]


class UserDetailsForm(forms.ModelForm):
    year_level = forms.ChoiceField(label="Year level", required=False, choices=YEAR_LEVEL_CHOICES)

    class Meta:
        model = User
        fields = ["first_name", "last_name", "email", "course", "year_level", "contact_number", "bio"]
        labels = {
            "course": "Course / Program",
            "contact_number": "Contact number",
            "bio": "About you",
        }
        help_texts = {
            "bio": "A line or two other officers see. Up to 280 characters.",
        }
        widgets = {
            "course": forms.TextInput(attrs={"placeholder": "e.g. BS Computer Science"}),
            "contact_number": forms.TextInput(attrs={"placeholder": "Optional", "inputmode": "tel", "autocomplete": "tel"}),
            "bio": forms.Textarea(attrs={"rows": 3, "placeholder": "Optional"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            existing = field.widget.attrs.get("class", "")
            field.widget.attrs["class"] = f"{existing} form-input".strip()
            if not field.widget.attrs.get("placeholder") and field.label and not isinstance(field.widget, forms.Select):
                field.widget.attrs["placeholder"] = f"Enter {field.label.lower()}"
        self.fields["email"].required = True

    def clean_email(self):
        email = self.cleaned_data["email"].lower()
        if User.objects.filter(email__iexact=email).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("Another account already uses this email.")
        return email
