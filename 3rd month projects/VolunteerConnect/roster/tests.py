"""
roster/tests.py – service-layer tests (Phase 2).

Covers every business rule from the SRS:
  1. Last-seat signup
  2. Concurrent last-seat race  (TransactionTestCase; skip on SQLite)
  3. Overlap rejection
  4. Back-to-back allowed
  5. Duplicate signup (safe result, not 500)
  6. Idempotent retry with idempotency_key
  7. Withdrawal (cancel) + waitlist promotion
  8. Unauthorized approval (wrong-zone Zone Lead)
  9. Volunteer cannot approve
 10. Capacity reduction below confirmed count (CP-5 policy):
     – latest confirmed → WAITLISTED
     – no rows deleted
     – audit rows exist
 11. Assign volunteer to clashing shift → rejected
 12. Audit row for accepted AND rejected actions
 13. Audit log immutable (no update / no delete)
 14. Organizer cannot modify another organizer's shift
 15. Capacity raise promotes waitlisted

Design: a base mixin creates reusable fixtures so each test is short.
"""

import threading
import unittest
from datetime import timedelta

from django.db import connection
from django.test import TestCase, TransactionTestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from audit.models import AuditLog
from roster.models import (
    Announcement, Event, Shift, Signup, Zone,
)
from roster.services import (
    approve_signup,
    assign_volunteer,
    cancel_signup,
    change_shift_capacity,
    signup_for_shift,
)


# ── Shared fixture mixin ─────────────────────────────────────────────

class FixtureMixin:
    """
    Creates a standard set of objects for every test.

    Hierarchy:
        Zone "Alpha" (led by zone_lead)
        └── Event "Test Event" (organised by organizer, PUBLISHED)
            └── Shift (today+1  09:00–12:00, capacity=3, PUBLISHED)

    Users: admin, organizer, zone_lead, vol1 … vol5
    """

    def set_up_fixtures(self):
        self.admin = User.objects.create_user(
            "admin", "admin@example.com", "pass",
            role=User.Role.ADMIN,
        )
        self.organizer = User.objects.create_user(
            "org", "org@example.com", "pass",
            role=User.Role.ORGANIZER,
        )
        self.other_org = User.objects.create_user(
            "org2", "org2@example.com", "pass",
            role=User.Role.ORGANIZER,
        )
        self.zone_lead = User.objects.create_user(
            "zl", "zl@example.com", "pass",
            role=User.Role.ZONE_LEAD,
        )
        self.other_zl = User.objects.create_user(
            "zl2", "zl2@example.com", "pass",
            role=User.Role.ZONE_LEAD,
        )
        # Volunteers
        self.vols = []
        for i in range(1, 6):
            v = User.objects.create_user(
                f"vol{i}", f"vol{i}@example.com", "pass",
                role=User.Role.VOLUNTEER,
            )
            self.vols.append(v)
        self.vol1, self.vol2, self.vol3, self.vol4, self.vol5 = self.vols

        self.zone = Zone.objects.create(name="Alpha", lead=self.zone_lead)
        self.other_zone = Zone.objects.create(name="Beta", lead=self.other_zl)

        # Base time: tomorrow 09:00 UTC
        self.base = (
            timezone.now().replace(hour=9, minute=0, second=0, microsecond=0)
            + timedelta(days=1)
        )

        self.event = Event.objects.create(
            title="Test Event",
            organizer=self.organizer,
            zone=self.zone,
            status=Event.Status.PUBLISHED,
        )

        # Default shift: 09:00–12:00, capacity 3
        self.shift = Shift.objects.create(
            event=self.event,
            start_at=self.base,
            end_at=self.base + timedelta(hours=3),
            capacity=3,
            status=Shift.Status.PUBLISHED,
        )


# ══════════════════════════════════════════════════════════════════════
#  SERVICE-LAYER TESTS  (use Django TestCase → wrapped in a transaction)
# ══════════════════════════════════════════════════════════════════════

class ServiceTests(FixtureMixin, TestCase):
    """Tests for roster/services.py business rules."""

    def setUp(self):
        self.set_up_fixtures()

    # ── 1. Last-seat signup ───────────────────────────────────────
    def test_last_seat_signup(self):
        """With capacity=1, one volunteer gets the seat."""
        self.shift.capacity = 1
        self.shift.save()

        result = signup_for_shift(self.vol1, self.shift)

        self.assertTrue(result.success)
        self.assertEqual(result.instance.status, Signup.Status.CONFIRMED)
        # Next volunteer is rejected
        result2 = signup_for_shift(self.vol2, self.shift)
        self.assertFalse(result2.success)
        self.assertIn("full", result2.message.lower())

    # ── 3. Overlap rejection ──────────────────────────────────────
    def test_overlap_rejection(self):
        """
        If vol1 is CONFIRMED for 09:00–12:00, signing up for
        10:00–13:00 (overlapping) must be rejected.
        """
        signup_for_shift(self.vol1, self.shift)  # 09–12 CONFIRMED

        overlapping = Shift.objects.create(
            event=self.event,
            start_at=self.base + timedelta(hours=1),   # 10:00
            end_at=self.base + timedelta(hours=4),      # 13:00
            capacity=5,
            status=Shift.Status.PUBLISHED,
        )
        result = signup_for_shift(self.vol1, overlapping)

        self.assertFalse(result.success)
        self.assertIn("overlapping", result.message.lower())

    # ── 4. Back-to-back allowed ───────────────────────────────────
    def test_back_to_back_allowed(self):
        """
        Shift A ends at 12:00 and shift B starts at 12:00 → OK.
        (strict inequality: existing.end > new.start is False when equal)
        """
        signup_for_shift(self.vol1, self.shift)  # 09–12

        adjacent = Shift.objects.create(
            event=self.event,
            start_at=self.base + timedelta(hours=3),   # 12:00
            end_at=self.base + timedelta(hours=6),      # 15:00
            capacity=5,
            status=Shift.Status.PUBLISHED,
        )
        result = signup_for_shift(self.vol1, adjacent)

        self.assertTrue(result.success)
        self.assertEqual(result.instance.status, Signup.Status.CONFIRMED)

    # ── 5. Duplicate signup → safe "already signed up" ────────────
    def test_duplicate_signup(self):
        """Second signup for same (shift, volunteer) returns a safe
        message, not a 500 error or IntegrityError."""
        signup_for_shift(self.vol1, self.shift)
        result = signup_for_shift(self.vol1, self.shift)

        self.assertTrue(result.success)  # not an error
        self.assertIn("already", result.message.lower())

    # ── 6. Idempotent retry with key ──────────────────────────────
    def test_idempotent_retry(self):
        """
        Two requests with the same idempotency_key return the same
        signup without creating a duplicate.
        """
        r1 = signup_for_shift(self.vol1, self.shift, idempotency_key="req-42")
        r2 = signup_for_shift(self.vol1, self.shift, idempotency_key="req-42")

        self.assertTrue(r1.success)
        self.assertTrue(r2.success)
        self.assertEqual(r1.instance.pk, r2.instance.pk)
        # Only one Signup row exists
        self.assertEqual(
            Signup.objects.filter(shift=self.shift, volunteer=self.vol1).count(),
            1,
        )

    # ── 7. Withdrawal + waitlist promotion ────────────────────────
    def test_cancel_and_waitlist_promotion(self):
        """
        1. Fill shift (cap=2) with vol1, vol2.
        2. Reduce capacity to 1 → vol2 (latest) goes WAITLISTED.
        3. Cancel vol1 → vol2 auto-promoted to CONFIRMED.
        """
        self.shift.capacity = 2
        self.shift.save()

        signup_for_shift(self.vol1, self.shift)
        signup_for_shift(self.vol2, self.shift)

        # Reduce capacity → vol2 waitlisted
        change_shift_capacity(self.organizer, self.shift, 1)
        self.vol2_signup = Signup.objects.get(
            shift=self.shift, volunteer=self.vol2,
        )
        self.assertEqual(self.vol2_signup.status, Signup.Status.WAITLISTED)

        # Cancel vol1 → vol2 promoted
        vol1_signup = Signup.objects.get(
            shift=self.shift, volunteer=self.vol1,
        )
        cancel_signup(self.vol1, vol1_signup)

        self.vol2_signup.refresh_from_db()
        self.assertEqual(self.vol2_signup.status, Signup.Status.CONFIRMED)

    # ── 8. Unauthorized approval (wrong-zone Zone Lead) ───────────
    def test_unauthorized_approval(self):
        """
        Zone Lead of *another* zone cannot approve a signup
        in this zone.
        """
        # Create a PENDING signup for vol1
        signup = Signup.objects.create(
            shift=self.shift, volunteer=self.vol1,
            status=Signup.Status.PENDING,
        )
        result = approve_signup(self.other_zl, signup)

        self.assertFalse(result.success)
        self.assertIn("not authorized", result.message.lower())

    # ── 9. Volunteer cannot approve ───────────────────────────────
    def test_volunteer_cannot_approve(self):
        """A volunteer user must not be able to approve signups."""
        signup = Signup.objects.create(
            shift=self.shift, volunteer=self.vol1,
            status=Signup.Status.PENDING,
        )
        result = approve_signup(self.vol2, signup)

        self.assertFalse(result.success)
        self.assertIn("not authorized", result.message.lower())

    # ── 10. Capacity reduction – CP-5 policy ──────────────────────
    def test_capacity_reduction(self):
        """
        CP-5: when capacity drops below confirmed count:
        (a) Most recently confirmed → WAITLISTED
        (b) No Signup rows are deleted
        (c) AuditLog rows exist for each move
        """
        # Fill shift (cap=3) with vol1, vol2, vol3
        signup_for_shift(self.vol1, self.shift)
        signup_for_shift(self.vol2, self.shift)
        signup_for_shift(self.vol3, self.shift)
        initial_count = Signup.objects.filter(shift=self.shift).count()

        # Clear audit to isolate capacity-change logs
        AuditLog.objects.all().delete()

        # Reduce capacity to 1 → vol3, vol2 should be waitlisted
        result = change_shift_capacity(self.organizer, self.shift, 1)
        self.assertTrue(result.success)

        # (a) Latest confirmed → WAITLISTED
        s3 = Signup.objects.get(shift=self.shift, volunteer=self.vol3)
        s2 = Signup.objects.get(shift=self.shift, volunteer=self.vol2)
        s1 = Signup.objects.get(shift=self.shift, volunteer=self.vol1)
        self.assertEqual(s3.status, Signup.Status.WAITLISTED)
        self.assertEqual(s2.status, Signup.Status.WAITLISTED)
        self.assertEqual(s1.status, Signup.Status.CONFIRMED)  # earliest kept

        # (b) No rows deleted
        self.assertEqual(
            Signup.objects.filter(shift=self.shift).count(),
            initial_count,
        )

        # (c) AuditLog rows exist for each waitlist move
        waitlist_logs = AuditLog.objects.filter(action="capacity_waitlist")
        self.assertEqual(waitlist_logs.count(), 2)

        # Announcement was created
        self.assertTrue(
            Announcement.objects.filter(event=self.event).exists(),
        )

    # ── 11. Assign volunteer to clashing shift → rejected ─────────
    def test_assign_clashing_rejected(self):
        """
        assign_volunteer must reject if the volunteer already has a
        confirmed signup for an overlapping shift.
        """
        signup_for_shift(self.vol1, self.shift)  # 09–12

        clashing = Shift.objects.create(
            event=self.event,
            start_at=self.base + timedelta(hours=2),   # 11:00
            end_at=self.base + timedelta(hours=5),      # 14:00
            capacity=5,
            status=Shift.Status.PUBLISHED,
        )
        result = assign_volunteer(self.organizer, self.vol1, clashing)

        self.assertFalse(result.success)
        self.assertIn("overlapping", result.message.lower())
        # Audit row for the rejection exists
        self.assertTrue(
            AuditLog.objects.filter(
                action="assign",
                result=AuditLog.Result.REJECTED,
            ).exists(),
        )

    # ── 12. Audit rows for accepted AND rejected actions ──────────
    def test_audit_accepted_and_rejected(self):
        """Both accepted and rejected actions produce AuditLog rows."""
        AuditLog.objects.all().delete()

        # Accepted: successful signup
        signup_for_shift(self.vol1, self.shift)
        # Rejected: signup for a DRAFT shift
        draft_shift = Shift.objects.create(
            event=self.event,
            start_at=self.base + timedelta(hours=10),
            end_at=self.base + timedelta(hours=12),
            capacity=5,
            status=Shift.Status.DRAFT,
        )
        signup_for_shift(self.vol2, draft_shift)

        accepted = AuditLog.objects.filter(result=AuditLog.Result.ACCEPTED)
        rejected = AuditLog.objects.filter(result=AuditLog.Result.REJECTED)
        self.assertTrue(accepted.exists(), "Expected at least one ACCEPTED log")
        self.assertTrue(rejected.exists(), "Expected at least one REJECTED log")

    # ── 13. Audit log is immutable ────────────────────────────────
    def test_audit_immutable(self):
        """AuditLog rows cannot be updated or deleted via the model."""
        signup_for_shift(self.vol1, self.shift)
        log = AuditLog.objects.first()
        self.assertIsNotNone(log)

        # Attempt to update → ValueError
        log.reason = "tampered"
        with self.assertRaises(ValueError):
            log.save()

        # Attempt to delete → ValueError
        with self.assertRaises(ValueError):
            log.delete()

    # ── 14. Organizer cannot modify another organizer's shift ─────
    def test_organizer_cannot_change_others_shift(self):
        """
        An Organizer who does NOT own the event must be rejected
        when trying to change shift capacity.
        """
        result = change_shift_capacity(self.other_org, self.shift, 10)

        self.assertFalse(result.success)
        self.assertIn("not authorized", result.message.lower())

    # ── 15. Capacity raise promotes waitlisted ────────────────────
    def test_capacity_raise_promotes_waitlisted(self):
        """When capacity is raised, waitlisted volunteers are
        promoted in created_at order (earliest first)."""
        self.shift.capacity = 2
        self.shift.save()

        signup_for_shift(self.vol1, self.shift)
        signup_for_shift(self.vol2, self.shift)

        # Reduce to 1 → vol2 waitlisted
        change_shift_capacity(self.organizer, self.shift, 1)
        s2 = Signup.objects.get(shift=self.shift, volunteer=self.vol2)
        self.assertEqual(s2.status, Signup.Status.WAITLISTED)

        # Raise to 2 → vol2 promoted
        change_shift_capacity(self.organizer, self.shift, 2)
        s2.refresh_from_db()
        self.assertEqual(s2.status, Signup.Status.CONFIRMED)


# ══════════════════════════════════════════════════════════════════════
#  CONCURRENT LAST-SEAT RACE (TransactionTestCase + threads)
# ══════════════════════════════════════════════════════════════════════

IS_SQLITE = connection.vendor == "sqlite"


@unittest.skipIf(
    IS_SQLITE,
    "SQLite ignores select_for_update – concurrency test requires PostgreSQL.",
)
class ConcurrentLastSeatTests(FixtureMixin, TransactionTestCase):
    """
    Two threads race for the last seat.  With select_for_update on
    PostgreSQL, exactly one wins and the other is rejected.

    Uses TransactionTestCase because threads need real committed data.
    """

    def setUp(self):
        self.set_up_fixtures()

    def test_concurrent_last_seat_race(self):
        self.shift.capacity = 1
        self.shift.save()

        results = {}
        barrier = threading.Barrier(2, timeout=5)

        def race(vol, label):
            barrier.wait()  # synchronise start
            results[label] = signup_for_shift(vol, self.shift)

        t1 = threading.Thread(target=race, args=(self.vol1, "t1"))
        t2 = threading.Thread(target=race, args=(self.vol2, "t2"))
        t1.start()
        t2.start()
        t1.join(timeout=10)
        t2.join(timeout=10)

        # Exactly one succeeded
        successes = [r for r in results.values() if r.success and
                     r.instance and r.instance.status == Signup.Status.CONFIRMED]
        failures = [r for r in results.values() if not r.success]

        self.assertEqual(len(successes), 1,
                         "Exactly one thread should win the last seat")
        self.assertEqual(len(failures), 1,
                         "Exactly one thread should be rejected")

        # Only 1 CONFIRMED signup in the database
        self.assertEqual(
            Signup.objects.filter(
                shift=self.shift, status=Signup.Status.CONFIRMED,
            ).count(),
            1,
        )


# ══════════════════════════════════════════════════════════════════════
#  VIEW, PERMISSION (403), LIVE API & SEARCH TESTS (Phase 5)
# ══════════════════════════════════════════════════════════════════════

class ViewPermissionAndApiTests(FixtureMixin, TestCase):
    """HTTP-level tests for views, 403 enforcement, live API, and filters."""

    def setUp(self):
        self.set_up_fixtures()

    def test_organizer_cannot_edit_another_organizers_event_url(self):
        """Direct URL GET/POST to another organizer's event returns 403."""
        self.client.force_login(self.other_org)
        resp_get = self.client.get(
            reverse("roster:event_edit", args=[self.event.pk])
        )
        self.assertEqual(resp_get.status_code, 403)

        resp_post = self.client.post(
            reverse("roster:event_publish", args=[self.event.pk])
        )
        self.assertEqual(resp_post.status_code, 403)

    def test_direct_url_bypass_returns_403(self):
        """Volunteers cannot access coordinator, event, or approval URLs."""
        pending = Signup.objects.create(
            shift=self.shift, volunteer=self.vol2, status=Signup.Status.PENDING
        )
        self.client.force_login(self.vol1)

        self.assertEqual(
            self.client.get(reverse("roster:coordinator_dashboard")).status_code,
            403,
        )
        self.assertEqual(
            self.client.get(reverse("roster:event_create")).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                reverse("roster:approve_signup", args=[pending.pk])
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                reverse("roster:cancel_signup", args=[pending.pk])
            ).status_code,
            403,
        )

    def test_live_endpoint_returns_correct_vacancies(self):
        """GET /api/shifts/live/ returns accurate filled/capacity/vacancies."""
        # Unauthenticated -> 401 JSON
        anon_resp = self.client.get(reverse("roster_api:live_shifts"))
        self.assertEqual(anon_resp.status_code, 401)

        # Sign up vol1 -> 1 filled, 2 vacancies (capacity=3)
        signup_for_shift(self.vol1, self.shift)

        self.client.force_login(self.vol2)
        resp = self.client.get(reverse("roster_api:live_shifts"))
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertIn("server_time_hms", data)
        shift_data = next(s for s in data["shifts"] if s["id"] == self.shift.pk)
        self.assertEqual(shift_data["filled"], 1)
        self.assertEqual(shift_data["capacity"], 3)
        self.assertEqual(shift_data["vacancies"], 2)

        # Organizer with no events in scope sees empty shifts list
        self.client.force_login(self.other_org)
        org_resp = self.client.get(reverse("roster_api:live_shifts")).json()
        self.assertEqual(org_resp["shifts"], [])

    def test_search_and_filter_server_side(self):
        """Server-side search (q, zone, only_open) filters shift_list."""
        other_event = Event.objects.create(
            title="Park Planting",
            organizer=self.other_org,
            zone=self.other_zone,
            status=Event.Status.PUBLISHED,
        )
        full_shift = Shift.objects.create(
            event=other_event,
            start_at=self.base + timedelta(days=1),
            end_at=self.base + timedelta(days=1, hours=2),
            capacity=1,
            status=Shift.Status.PUBLISHED,
        )
        signup_for_shift(self.vol1, full_shift)

        self.client.force_login(self.vol2)

        # Keyword search
        r_q = self.client.get(reverse("roster:shift_list"), {"q": "Park"})
        self.assertContains(r_q, "Park Planting")
        self.assertNotContains(r_q, "Test Event")

        # Zone filter
        r_z = self.client.get(
            reverse("roster:shift_list"), {"zone": str(self.zone.pk)}
        )
        self.assertContains(r_z, "Test Event")
        self.assertNotContains(r_z, "Park Planting")

        # Only open shifts hides full_shift
        r_open = self.client.get(
            reverse("roster:shift_list"), {"only_open": "1"}
        )
        self.assertContains(r_open, "Test Event")
        self.assertNotContains(r_open, "Park Planting")
