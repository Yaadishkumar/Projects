"""
Custom User model for VolunteerConnect.

Design decisions:
- Extends AbstractUser so we inherit Django's password hashing, login,
  permissions, and admin integration out of the box.
- A single `role` CharField with four choices controls what each user
  can do.  Using a field (not groups) keeps queries simple and makes
  the permission model easy to explain in a viva.
- created_at / updated_at on every model per the SRS.
"""

from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    """Application user with one of four roles."""

    class Role(models.TextChoices):
        VOLUNTEER = "VOLUNTEER", "Volunteer"
        ORGANIZER = "ORGANIZER", "Organizer"
        ZONE_LEAD = "ZONE_LEAD", "Zone Lead"
        ADMIN = "ADMIN", "Administrator"

    role = models.CharField(
        max_length=20,
        choices=Role.choices,
        default=Role.VOLUNTEER,
        help_text="Determines what the user can see and do.",
    )
    # Timestamps required by the SRS on every model.
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.username} ({self.get_role_display()})"

    # ── Convenience role checks (keep views clean) ─────────────────
    @property
    def is_volunteer(self):
        return self.role == self.Role.VOLUNTEER

    @property
    def is_organizer(self):
        return self.role == self.Role.ORGANIZER

    @property
    def is_zone_lead(self):
        return self.role == self.Role.ZONE_LEAD

    @property
    def is_admin_role(self):
        """True if the user has the ADMIN *application* role."""
        return self.role == self.Role.ADMIN
