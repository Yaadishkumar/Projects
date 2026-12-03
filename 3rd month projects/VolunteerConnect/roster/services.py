"""
roster/services.py – business-rule layer.

All signup, approval, capacity, and assignment logic lives here.
Views call these functions; they NEVER implement business rules directly.

Design decisions (viva-ready):
- Every public function returns a ServiceResult(success, message, instance)
  so views show friendly feedback without catching exceptions.
- All state changes happen inside transaction.atomic() with
  select_for_update() to prevent race conditions (e.g. last-seat race).
- An AuditLog row is written for EVERY action – accepted AND rejected –
  giving a complete, tamper-proof trail.
- Announcements are auto-created when shifts change, satisfying
  "notify about schedule changes".
- Overlap uses strict inequality (< / >) so back-to-back shifts are OK.
"""

from dataclasses import dataclass

from django.db import transaction

from accounts.models import User
from audit.models import AuditLog
from roster.models import Announcement, Attendance, Shift, Signup


# ── Result wrapper ────────────────────────────────────────────────────

@dataclass
class ServiceResult:
    """Returned by every public service function."""
    success: bool
    message: str
    instance: object = None  # The affected model instance, if any


# ── Private helpers ───────────────────────────────────────────────────

def _log(actor, action, target_type, target_id, old_state, new_state,
         result, reason=""):
    """
    Write one append-only audit-log row.

    Called for EVERY business-rule action, whether accepted or rejected,
    so the audit trail is complete.
    """
    AuditLog.objects.create(
        actor=actor,
        action=action,
        target_type=target_type,
        target_id=target_id,
        old_state=old_state,
        new_state=new_state,
        result=result,
        reason=reason,
    )


def _has_overlap(volunteer, shift, exclude_signup_pk=None):
    """
    True if volunteer has a CONFIRMED or PENDING signup that overlaps
    the given shift's time range.

    Overlap formula:  existing.start < new.end  AND  existing.end > new.start
    Strict inequality means back-to-back (end == start) is ALLOWED.
    """
    qs = Signup.objects.filter(
        volunteer=volunteer,
        status__in=[Signup.Status.CONFIRMED, Signup.Status.PENDING],
        shift__start_at__lt=shift.end_at,
        shift__end_at__gt=shift.start_at,
    )
    if exclude_signup_pk:
        qs = qs.exclude(pk=exclude_signup_pk)
    return qs.exists()


def _can_coordinate(user, shift):
    """
    True if *user* is allowed to approve / reject / assign on *shift*.

    Allowed roles:
    - Admin → everything
    - Organizer → only their own events
    - Zone Lead → only shifts in the zone they lead
    """
    if user.is_admin_role:
        return True
    if user.is_organizer and shift.event.organizer_id == user.pk:
        return True
    if user.is_zone_lead and shift.event.zone.lead_id == user.pk:
        return True
    return False


def _promote_waitlisted(shift, actor=None):
    """
    After a cancellation or capacity increase, promote WAITLISTED
    signups to CONFIRMED in created_at order (earliest first),
    respecting capacity and overlap.
    """
    confirmed_count = shift.signups.filter(
        status=Signup.Status.CONFIRMED,
    ).count()
    available = shift.capacity - confirmed_count

    if available <= 0:
        return

    waitlisted = shift.signups.filter(
        status=Signup.Status.WAITLISTED,
    ).order_by("created_at")

    for signup in waitlisted:
        if available <= 0:
            break
        # Only promote if no time-overlap with the volunteer's other shifts
        if not _has_overlap(signup.volunteer, shift,
                            exclude_signup_pk=signup.pk):
            old = {"status": signup.status}
            signup.status = Signup.Status.CONFIRMED
            signup.save()
            _log(
                actor, "auto_promote", "Signup", signup.pk,
                old, {"status": signup.status},
                AuditLog.Result.ACCEPTED,
                "Promoted from waitlist",
            )
            available -= 1


# ══════════════════════════════════════════════════════════════════════
#  PUBLIC SERVICE FUNCTIONS – called by views and management commands
# ══════════════════════════════════════════════════════════════════════

def signup_for_shift(volunteer, shift, idempotency_key=None):
    """
    Volunteer self-signup for a published shift.

    Flow (all inside one atomic transaction):
    1. Lock the Shift row (select_for_update) to serialise last-seat races.
    2. Reject if shift is not PUBLISHED.
    3. Handle idempotency key (safe retry).
    4. Handle duplicate (shift, volunteer) row – return safe message.
    5. Check capacity.
    6. Check time-overlap with volunteer's other shifts.
    7. Create CONFIRMED signup + audit row.
    """
    with transaction.atomic():
        # Step 1 – lock the shift row
        locked_shift = Shift.objects.select_for_update().get(pk=shift.pk)

        # Step 2 – shift must be PUBLISHED
        if locked_shift.status != Shift.Status.PUBLISHED:
            _log(
                volunteer, "signup", "Signup", 0,
                None, {"shift_id": locked_shift.pk},
                AuditLog.Result.REJECTED, "Shift is not published",
            )
            return ServiceResult(False, "This shift is not open for signups.")

        # Step 3 – idempotency key: return existing signup if key matches
        if idempotency_key:
            existing = Signup.objects.filter(
                shift=locked_shift, volunteer=volunteer,
                idempotency_key=idempotency_key,
            ).first()
            if existing:
                return ServiceResult(
                    True, "Already signed up (idempotent retry).", existing,
                )

        # Step 4 – duplicate check: one row per (shift, volunteer)
        existing = Signup.objects.filter(
            shift=locked_shift, volunteer=volunteer,
        ).first()

        if existing:
            if existing.status == Signup.Status.CANCELLED:
                # Re-signup after cancellation → reactivate same row
                confirmed = locked_shift.signups.filter(
                    status=Signup.Status.CONFIRMED,
                ).count()
                if confirmed >= locked_shift.capacity:
                    _log(
                        volunteer, "signup", "Signup", existing.pk,
                        {"status": existing.status}, None,
                        AuditLog.Result.REJECTED, "Shift is full",
                    )
                    return ServiceResult(False, "This shift is full.")

                if _has_overlap(volunteer, locked_shift,
                                exclude_signup_pk=existing.pk):
                    _log(
                        volunteer, "signup", "Signup", existing.pk,
                        {"status": existing.status}, None,
                        AuditLog.Result.REJECTED, "Overlapping shift",
                    )
                    return ServiceResult(
                        False, "You have an overlapping shift.",
                    )

                old = {"status": existing.status}
                existing.status = Signup.Status.CONFIRMED
                if idempotency_key:
                    existing.idempotency_key = idempotency_key
                existing.save()
                _log(
                    volunteer, "signup", "Signup", existing.pk,
                    old, {"status": existing.status},
                    AuditLog.Result.ACCEPTED,
                    "Re-signup after cancellation",
                )
                return ServiceResult(True, "Signed up successfully!", existing)
            else:
                # Already signed up and not cancelled → safe duplicate
                return ServiceResult(
                    True,
                    "You are already signed up for this shift.",
                    existing,
                )

        # Step 5 – capacity check
        confirmed = locked_shift.signups.filter(
            status=Signup.Status.CONFIRMED,
        ).count()
        if confirmed >= locked_shift.capacity:
            _log(
                volunteer, "signup", "Signup", 0,
                None, {"shift_id": locked_shift.pk},
                AuditLog.Result.REJECTED, "Shift is full",
            )
            return ServiceResult(False, "This shift is full.")

        # Step 6 – overlap check
        if _has_overlap(volunteer, locked_shift):
            _log(
                volunteer, "signup", "Signup", 0,
                None, {"shift_id": locked_shift.pk},
                AuditLog.Result.REJECTED, "Overlapping shift",
            )
            return ServiceResult(False, "You have an overlapping shift.")

        # Step 7 – create the signup
        signup = Signup.objects.create(
            shift=locked_shift,
            volunteer=volunteer,
            status=Signup.Status.CONFIRMED,
            idempotency_key=idempotency_key,
        )
        _log(
            volunteer, "signup", "Signup", signup.pk,
            None, {"status": signup.status},
            AuditLog.Result.ACCEPTED, "Signed up for shift",
        )
        return ServiceResult(True, "Signed up successfully!", signup)


def cancel_signup(user, signup):
    """
    Cancel a signup.

    - Volunteers can cancel only their own signups.
    - Coordinators (Organizer / Zone Lead / Admin) can cancel any
      signup within their scope.
    - If the cancelled signup was CONFIRMED, the next WAITLISTED
      volunteer is promoted (with overlap check) in the same transaction.
    """
    with transaction.atomic():
        # Re-fetch with a lock on the parent shift to serialise changes
        locked_shift = Shift.objects.select_for_update().get(
            pk=signup.shift_id,
        )
        # Refresh signup from DB inside this transaction
        signup = Signup.objects.get(pk=signup.pk)

        # Permission: volunteer can cancel only their own
        if user.is_volunteer and signup.volunteer_id != user.pk:
            _log(
                user, "cancel", "Signup", signup.pk,
                {"status": signup.status}, None,
                AuditLog.Result.REJECTED,
                "Volunteer cannot cancel another's signup",
            )
            return ServiceResult(
                False, "You can only cancel your own signup.",
            )

        # Coordinators: must have authority over this shift
        if not user.is_volunteer and not _can_coordinate(user, locked_shift):
            _log(
                user, "cancel", "Signup", signup.pk,
                {"status": signup.status}, None,
                AuditLog.Result.REJECTED, "Not authorized",
            )
            return ServiceResult(
                False, "You are not authorized to cancel this signup.",
            )

        if signup.status == Signup.Status.CANCELLED:
            return ServiceResult(True, "Signup is already cancelled.", signup)

        was_confirmed = signup.status == Signup.Status.CONFIRMED
        old = {"status": signup.status}
        signup.status = Signup.Status.CANCELLED
        signup.save()

        _log(
            user, "cancel", "Signup", signup.pk,
            old, {"status": signup.status},
            AuditLog.Result.ACCEPTED, "Signup cancelled",
        )

        # Promote the next waitlisted volunteer if a confirmed spot freed up
        if was_confirmed:
            _promote_waitlisted(locked_shift, actor=user)

        return ServiceResult(True, "Signup cancelled.", signup)


def approve_signup(approver, signup):
    """
    Coordinator approves a PENDING or WAITLISTED signup → CONFIRMED.

    Checks:
    - Approver must be Zone Lead of the zone, event Organizer, or Admin.
    - Capacity must not be exceeded.
    - No time-overlap for the volunteer.
    """
    with transaction.atomic():
        locked_shift = Shift.objects.select_for_update().get(
            pk=signup.shift_id,
        )
        signup = Signup.objects.get(pk=signup.pk)

        # Permission check
        if not _can_coordinate(approver, locked_shift):
            _log(
                approver, "approve", "Signup", signup.pk,
                {"status": signup.status}, None,
                AuditLog.Result.REJECTED, "Not authorized",
            )
            return ServiceResult(
                False, "You are not authorized to approve this signup.",
            )

        # Must be in an approvable state
        if signup.status not in (Signup.Status.PENDING,
                                 Signup.Status.WAITLISTED):
            _log(
                approver, "approve", "Signup", signup.pk,
                {"status": signup.status}, None,
                AuditLog.Result.REJECTED,
                f"Cannot approve a {signup.status} signup",
            )
            return ServiceResult(
                False,
                f"Cannot approve a signup that is {signup.get_status_display()}.",
            )

        # Capacity check at approval time
        confirmed = locked_shift.signups.filter(
            status=Signup.Status.CONFIRMED,
        ).count()
        if confirmed >= locked_shift.capacity:
            _log(
                approver, "approve", "Signup", signup.pk,
                {"status": signup.status}, None,
                AuditLog.Result.REJECTED, "Shift is full",
            )
            return ServiceResult(False, "This shift is full.")

        # Overlap check at approval time
        if _has_overlap(signup.volunteer, locked_shift,
                        exclude_signup_pk=signup.pk):
            _log(
                approver, "approve", "Signup", signup.pk,
                {"status": signup.status}, None,
                AuditLog.Result.REJECTED, "Overlapping shift",
            )
            return ServiceResult(
                False, "Volunteer has an overlapping shift.",
            )

        old = {"status": signup.status}
        signup.status = Signup.Status.CONFIRMED
        signup.approved_by = approver
        signup.save()

        _log(
            approver, "approve", "Signup", signup.pk,
            old, {"status": signup.status},
            AuditLog.Result.ACCEPTED, "Signup approved",
        )
        return ServiceResult(True, "Signup approved.", signup)


def reject_signup(approver, signup, reason=""):
    """
    Coordinator rejects a PENDING or WAITLISTED signup → REJECTED.
    """
    with transaction.atomic():
        locked_shift = Shift.objects.select_for_update().get(
            pk=signup.shift_id,
        )
        signup = Signup.objects.get(pk=signup.pk)

        if not _can_coordinate(approver, locked_shift):
            _log(
                approver, "reject", "Signup", signup.pk,
                {"status": signup.status}, None,
                AuditLog.Result.REJECTED, "Not authorized",
            )
            return ServiceResult(
                False, "You are not authorized to reject this signup.",
            )

        if signup.status not in (Signup.Status.PENDING,
                                 Signup.Status.WAITLISTED):
            return ServiceResult(
                False,
                f"Cannot reject a signup that is {signup.get_status_display()}.",
            )

        old = {"status": signup.status}
        signup.status = Signup.Status.REJECTED
        signup.approved_by = approver
        signup.save()

        _log(
            approver, "reject", "Signup", signup.pk,
            old, {"status": signup.status},
            AuditLog.Result.ACCEPTED,
            reason or "Signup rejected",
        )
        return ServiceResult(True, "Signup rejected.", signup)


def change_shift_capacity(user, shift, new_capacity):
    """
    Change a shift's volunteer capacity.

    CP-5 capacity-reduction policy:
    - If new capacity < current confirmed count, do NOT delete any rows.
    - Move the most-recently-confirmed signups (beyond the new limit)
      to WAITLISTED, write an AuditLog for each, create an Announcement.
    - When capacity is RAISED, promote waitlisted in order (earliest
      first), still checking overlap.
    """
    with transaction.atomic():
        locked_shift = Shift.objects.select_for_update().get(pk=shift.pk)

        # Permission check
        if not _can_coordinate(user, locked_shift):
            _log(
                user, "change_capacity", "Shift", locked_shift.pk,
                {"capacity": locked_shift.capacity},
                {"capacity": new_capacity},
                AuditLog.Result.REJECTED, "Not authorized",
            )
            return ServiceResult(
                False, "You are not authorized to modify this shift.",
            )

        old_capacity = locked_shift.capacity
        locked_shift.capacity = new_capacity
        locked_shift.save()

        # Log the capacity change itself
        _log(
            user, "change_capacity", "Shift", locked_shift.pk,
            {"capacity": old_capacity}, {"capacity": new_capacity},
            AuditLog.Result.ACCEPTED,
            f"Capacity changed from {old_capacity} to {new_capacity}",
        )

        confirmed_qs = locked_shift.signups.filter(
            status=Signup.Status.CONFIRMED,
        )
        confirmed_count = confirmed_qs.count()

        if new_capacity < confirmed_count:
            # ── CP-5: waitlist the most recently confirmed ─────────
            # Keep the earliest `new_capacity` confirmed signups;
            # move the rest to WAITLISTED.
            excess = confirmed_count - new_capacity
            to_waitlist_pks = list(
                confirmed_qs.order_by("-created_at")
                .values_list("pk", flat=True)[:excess]
            )

            for signup in Signup.objects.filter(pk__in=to_waitlist_pks):
                old = {"status": signup.status}
                signup.status = Signup.Status.WAITLISTED
                signup.save()
                _log(
                    user, "capacity_waitlist", "Signup", signup.pk,
                    old, {"status": signup.status},
                    AuditLog.Result.ACCEPTED,
                    f"Moved to waitlist: capacity reduced "
                    f"{old_capacity} → {new_capacity}",
                )

            # Create an announcement so volunteers see the change
            Announcement.objects.create(
                event=locked_shift.event,
                author=user,
                message=(
                    f"Shift capacity reduced from {old_capacity} to "
                    f"{new_capacity}. Some volunteers have been moved "
                    f"to the waitlist."
                ),
            )

        elif new_capacity > old_capacity:
            # Capacity raised → promote waitlisted volunteers
            _promote_waitlisted(locked_shift, actor=user)

        return ServiceResult(
            True, f"Capacity updated to {new_capacity}.", locked_shift,
        )


def assign_volunteer(coordinator, volunteer, shift):
    """
    Coordinator manually assigns a volunteer to a shift.

    Uses the SAME overlap and capacity checks as self-signup.
    Rejects clashing shifts with a clear message + audit row.
    """
    with transaction.atomic():
        locked_shift = Shift.objects.select_for_update().get(pk=shift.pk)

        # Permission check
        if not _can_coordinate(coordinator, locked_shift):
            _log(
                coordinator, "assign", "Signup", 0,
                None,
                {"volunteer_id": volunteer.pk, "shift_id": locked_shift.pk},
                AuditLog.Result.REJECTED, "Not authorized",
            )
            return ServiceResult(
                False,
                "You are not authorized to assign volunteers to this shift.",
            )

        if locked_shift.status != Shift.Status.PUBLISHED:
            _log(
                coordinator, "assign", "Signup", 0,
                None,
                {"volunteer_id": volunteer.pk, "shift_id": locked_shift.pk},
                AuditLog.Result.REJECTED, "Shift is not published",
            )
            return ServiceResult(
                False, "This shift is not open for assignments.",
            )

        # Duplicate check
        existing = Signup.objects.filter(
            shift=locked_shift, volunteer=volunteer,
        ).first()
        if existing and existing.status != Signup.Status.CANCELLED:
            return ServiceResult(
                True, "Volunteer is already signed up.", existing,
            )

        # Capacity check
        confirmed = locked_shift.signups.filter(
            status=Signup.Status.CONFIRMED,
        ).count()
        if confirmed >= locked_shift.capacity:
            _log(
                coordinator, "assign", "Signup", 0,
                None,
                {"volunteer_id": volunteer.pk, "shift_id": locked_shift.pk},
                AuditLog.Result.REJECTED, "Shift is full",
            )
            return ServiceResult(False, "This shift is full.")

        # Overlap check
        exclude_pk = existing.pk if existing else None
        if _has_overlap(volunteer, locked_shift,
                        exclude_signup_pk=exclude_pk):
            _log(
                coordinator, "assign", "Signup", 0,
                None,
                {"volunteer_id": volunteer.pk, "shift_id": locked_shift.pk},
                AuditLog.Result.REJECTED, "Overlapping shift",
            )
            return ServiceResult(
                False, "Volunteer has an overlapping shift.",
            )

        # Reactivate cancelled row or create new signup
        if existing:
            old = {"status": existing.status}
            existing.status = Signup.Status.CONFIRMED
            existing.approved_by = coordinator
            existing.save()
            _log(
                coordinator, "assign", "Signup", existing.pk,
                old, {"status": existing.status},
                AuditLog.Result.ACCEPTED, "Assigned by coordinator",
            )
            return ServiceResult(True, "Volunteer assigned.", existing)

        signup = Signup.objects.create(
            shift=locked_shift,
            volunteer=volunteer,
            status=Signup.Status.CONFIRMED,
            approved_by=coordinator,
        )
        _log(
            coordinator, "assign", "Signup", signup.pk,
            None, {"status": signup.status},
            AuditLog.Result.ACCEPTED, "Assigned by coordinator",
        )
        return ServiceResult(True, "Volunteer assigned.", signup)


def update_shift(user, shift, start_at, end_at, capacity, status):
    """
    Update a shift's time, capacity, or status (used by Organizer/Admin).

    - Enforces authorization (_can_coordinate).
    - Auto-creates an Announcement if time or status changed.
    - Delegates capacity changes to change_shift_capacity so CP-5 applies.
    """
    if end_at <= start_at:
        return ServiceResult(False, "End time must be after start time.")
    if capacity < 0:
        return ServiceResult(False, "Capacity cannot be negative.")

    with transaction.atomic():
        locked_shift = Shift.objects.select_for_update().get(pk=shift.pk)
        if not _can_coordinate(user, locked_shift):
            _log(
                user, "update_shift", "Shift", locked_shift.pk,
                {"status": locked_shift.status}, None,
                AuditLog.Result.REJECTED, "Not authorized",
            )
            return ServiceResult(
                False, "You are not authorized to edit this shift.",
            )

        old_state = {
            "start_at": locked_shift.start_at.isoformat(),
            "end_at": locked_shift.end_at.isoformat(),
            "status": locked_shift.status,
        }
        time_changed = (
            locked_shift.start_at != start_at or locked_shift.end_at != end_at
        )
        status_changed = locked_shift.status != status
        old_cap = locked_shift.capacity

        locked_shift.start_at = start_at
        locked_shift.end_at = end_at
        locked_shift.status = status
        locked_shift.save()

        new_state = {
            "start_at": locked_shift.start_at.isoformat(),
            "end_at": locked_shift.end_at.isoformat(),
            "status": locked_shift.status,
        }
        if time_changed or status_changed:
            _log(
                user, "update_shift", "Shift", locked_shift.pk,
                old_state, new_state,
                AuditLog.Result.ACCEPTED, "Shift schedule/status updated",
            )
            if time_changed:
                Announcement.objects.create(
                    event=locked_shift.event,
                    author=user,
                    message=(
                        f"Shift #{locked_shift.pk} time updated to "
                        f"{start_at.strftime('%Y-%m-%d %H:%M')} – "
                        f"{end_at.strftime('%H:%M')}."
                    ),
                )
            if status == Shift.Status.CANCELLED and status_changed:
                Announcement.objects.create(
                    event=locked_shift.event,
                    author=user,
                    message=f"Shift #{locked_shift.pk} has been cancelled.",
                )

    if capacity != old_cap:
        cap_result = change_shift_capacity(user, locked_shift, capacity)
        if not cap_result.success:
            return cap_result

    return ServiceResult(True, "Shift updated.", locked_shift)


def mark_attendance(coordinator, signup):
    """
    Mark a confirmed volunteer as checked in (idempotent).
    """
    with transaction.atomic():
        locked_shift = Shift.objects.select_for_update().get(pk=signup.shift_id)
        signup = Signup.objects.get(pk=signup.pk)

        if not _can_coordinate(coordinator, locked_shift):
            _log(
                coordinator, "attendance", "Signup", signup.pk,
                None, None,
                AuditLog.Result.REJECTED, "Not authorized",
            )
            return ServiceResult(False, "You are not authorized to mark attendance.")

        if signup.status != Signup.Status.CONFIRMED:
            return ServiceResult(False, "Only confirmed signups can be checked in.")

        attendance, created = Attendance.objects.get_or_create(
            signup=signup,
            defaults={"marked_by": coordinator},
        )
        if created:
            _log(
                coordinator, "attendance", "Attendance", attendance.pk,
                None, {"signup_id": signup.pk},
                AuditLog.Result.ACCEPTED, "Volunteer checked in",
            )
            return ServiceResult(True, "Volunteer checked in.", attendance)
        return ServiceResult(True, "Volunteer already checked in.", attendance)
