"""
roster models – Zone, Event, Shift, Signup, Attendance, Announcement.

Design decisions (viva-ready):
- Zone has a nullable `lead` FK so a zone can exist before a lead is
  assigned.
- Event status is controlled by an Organizer: DRAFT → PUBLISHED → CANCELLED.
- Shift has DB-level CheckConstraints for end_at > start_at and
  capacity >= 0 so invalid data is impossible even via raw SQL.
- Signup uses a UniqueConstraint(shift, volunteer) to prevent duplicates.
  Re-signup after cancellation reuses the same row (toggling status)
  instead of inserting a new one, satisfying the idempotency requirement.
- Attendance is a OneToOneField on Signup, so each signup can be
  checked in at most once.
- Announcement is auto-created by the service layer when a shift changes.
  It is linked to the event (not the shift) so volunteers on any shift
  of that event see it.
"""

from django.conf import settings
from django.db import models


# ── Zone ──────────────────────────────────────────────────────────────

class Zone(models.Model):
    """A physical or logical area within the event space."""

    name = models.CharField(max_length=100, unique=True)
    lead = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="led_zones",
        help_text="Zone Lead responsible for this zone.",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.name


# ── Event ─────────────────────────────────────────────────────────────

class Event(models.Model):
    """A volunteer event managed by an Organizer."""

    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Draft"
        PUBLISHED = "PUBLISHED", "Published"
        CANCELLED = "CANCELLED", "Cancelled"

    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    organizer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="organized_events",
    )
    zone = models.ForeignKey(Zone, on_delete=models.CASCADE, related_name="events")
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.DRAFT,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.title} ({self.get_status_display()})"


# ── Shift ─────────────────────────────────────────────────────────────

class Shift(models.Model):
    """A single time slot within an event that volunteers can sign up for."""

    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Draft"
        PUBLISHED = "PUBLISHED", "Published"
        CANCELLED = "CANCELLED", "Cancelled"

    event = models.ForeignKey(Event, on_delete=models.CASCADE, related_name="shifts")
    start_at = models.DateTimeField()
    end_at = models.DateTimeField()
    capacity = models.PositiveIntegerField(
        help_text="Maximum number of confirmed volunteers for this shift.",
    )
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.DRAFT,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            # DB-level: a shift must end after it starts.
            models.CheckConstraint(
                condition=models.Q(end_at__gt=models.F("start_at")),
                name="shift_end_after_start",
            ),
            # DB-level: capacity must be non-negative (PositiveIntegerField
            # already enforces >= 0 at the ORM level, but the constraint
            # protects against raw SQL or admin overrides).
            models.CheckConstraint(
                condition=models.Q(capacity__gte=0),
                name="shift_capacity_non_negative",
            ),
        ]

    def __str__(self):
        return f"Shift {self.pk} @ {self.event.title}"

    @property
    def confirmed_count(self):
        """Number of CONFIRMED signups – used for vacancy calculation."""
        return self.signups.filter(status=Signup.Status.CONFIRMED).count()

    @property
    def vacancies(self):
        """Remaining spots for confirmed volunteers."""
        return max(0, self.capacity - self.confirmed_count)


# ── Signup ────────────────────────────────────────────────────────────

class Signup(models.Model):
    """
    A volunteer's registration for a specific shift.

    One row per (shift, volunteer) pair.  After cancellation, re-signup
    reactivates the same row to avoid duplicate-key issues.
    """

    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        CONFIRMED = "CONFIRMED", "Confirmed"
        WAITLISTED = "WAITLISTED", "Waitlisted"
        CANCELLED = "CANCELLED", "Cancelled"
        REJECTED = "REJECTED", "Rejected"

    shift = models.ForeignKey(Shift, on_delete=models.CASCADE, related_name="signups")
    volunteer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="signups",
    )
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.PENDING,
    )
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="approved_signups",
        help_text="Coordinator who approved or rejected this signup.",
    )
    idempotency_key = models.CharField(
        max_length=100,
        null=True,
        blank=True,
        help_text="Client-supplied key to make retried requests safe.",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            # One signup row per (shift, volunteer) pair.
            models.UniqueConstraint(
                fields=["shift", "volunteer"],
                name="unique_shift_volunteer",
            ),
        ]

    def __str__(self):
        return f"{self.volunteer.username} → {self.shift} ({self.get_status_display()})"


# ── Attendance ────────────────────────────────────────────────────────

class Attendance(models.Model):
    """Check-in record for a confirmed signup."""

    signup = models.OneToOneField(
        Signup, on_delete=models.CASCADE, related_name="attendance",
    )
    checked_in_at = models.DateTimeField(auto_now_add=True)
    marked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="marked_attendances",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Attendance for {self.signup}"


# ── Announcement ──────────────────────────────────────────────────────

class Announcement(models.Model):
    """
    Notification message linked to an event.

    Auto-created by the service layer when a shift is modified
    (time change, capacity change, cancellation) so that volunteers
    with active signups on that event see the update on their dashboard.
    """

    event = models.ForeignKey(
        Event, on_delete=models.CASCADE, related_name="announcements",
    )
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="announcements",
    )
    message = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Announcement: {self.message[:50]}…"
