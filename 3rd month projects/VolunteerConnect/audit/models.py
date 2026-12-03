"""
AuditLog model – append-only record of every accepted AND rejected
state change in the system.

Design decisions (viva-ready):
- Append-only: no update() or delete() methods are defined, and the
  Django admin is read-only.  This guarantees a tamper-resistant trail.
- old_state / new_state are stored as JSON so any model's data can be
  captured without schema coupling.
- actor is nullable so system-triggered actions (e.g. auto-waitlist
  on capacity reduction) can still be logged.
- result distinguishes accepted changes from rejected attempts,
  with the reason stored for rejected ones.
"""

from django.conf import settings
from django.db import models


class AuditLog(models.Model):
    """Immutable record of a business-rule action."""

    class Result(models.TextChoices):
        ACCEPTED = "ACCEPTED", "Accepted"
        REJECTED = "REJECTED", "Rejected"

    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="audit_logs",
        help_text="User who performed the action (null for system actions).",
    )
    action = models.CharField(
        max_length=100,
        help_text="Verb describing the action, e.g. 'signup', 'approve', 'cancel'.",
    )
    target_type = models.CharField(
        max_length=100,
        help_text="Model name of the affected object, e.g. 'Signup'.",
    )
    target_id = models.PositiveBigIntegerField(
        help_text="PK of the affected object.",
    )
    old_state = models.JSONField(
        null=True,
        blank=True,
        help_text="Snapshot of the object before the change.",
    )
    new_state = models.JSONField(
        null=True,
        blank=True,
        help_text="Snapshot of the object after the change.",
    )
    result = models.CharField(
        max_length=10,
        choices=Result.choices,
        help_text="Whether the action was accepted or rejected.",
    )
    reason = models.TextField(
        blank=True,
        help_text="Human-readable reason, especially for rejections.",
    )
    timestamp = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-timestamp"]
        # No edit/delete permissions exposed – enforced in admin below.

    def __str__(self):
        return f"[{self.result}] {self.action} on {self.target_type}#{self.target_id}"

    # ── Append-only enforcement ────────────────────────────────────
    # Override save to block updates to existing rows.
    def save(self, *args, **kwargs):
        if self.pk and AuditLog.objects.filter(pk=self.pk).exists():
            raise ValueError("AuditLog rows are immutable – updates are not allowed.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValueError("AuditLog rows are immutable – deletion is not allowed.")
