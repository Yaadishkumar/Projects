"""
accounts/forms.py – volunteer-only registration form.

Design decision (viva-ready):
- Public registration only creates VOLUNTEER accounts.  The `role` field
  is intentionally omitted from the form and forced server-side in save(),
  so a user cannot self-elevate to Organizer or Admin via POST tampering.
"""

from django import forms
from django.contrib.auth.forms import UserCreationForm

from .models import User


class VolunteerRegisterForm(UserCreationForm):
    """Registration form that always creates a VOLUNTEER user."""

    email = forms.EmailField(required=True)
    first_name = forms.CharField(max_length=150, required=False)
    last_name = forms.CharField(max_length=150, required=False)

    class Meta:
        model = User
        fields = ("username", "email", "first_name", "last_name")

    def save(self, commit=True):
        user = super().save(commit=False)
        # Always force VOLUNTEER role on self-registration
        user.role = User.Role.VOLUNTEER
        if commit:
            user.save()
        return user
