"""accounts/tests.py – registration & role-enforcement tests."""

from django.test import TestCase
from django.urls import reverse

from accounts.models import User


class AccountTests(TestCase):
    def test_register_forces_volunteer_role_even_if_tampered(self):
        """
        Public registration must always assign VOLUNTEER role,
        ignoring any tampered 'role' POST parameter.
        """
        resp = self.client.post(
            reverse("accounts:register"),
            {
                "username": "newvol",
                "email": "newvol@example.com",
                "first_name": "New",
                "last_name": "Volunteer",
                "password1": "StrongPass123!",
                "password2": "StrongPass123!",
                "role": User.Role.ADMIN,  # attempted privilege escalation
            },
        )
        self.assertEqual(resp.status_code, 302)
        user = User.objects.get(username="newvol")
        self.assertEqual(user.role, User.Role.VOLUNTEER)
