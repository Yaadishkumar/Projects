"""
roster/views.py – HTTP views for volunteers, organizers, and coordinators.

Design decisions (viva-ready):
- Views are thin: they validate forms, check route-level permissions
  (raising PermissionDenied -> HTTP 403 on unauthorized access), and
  delegate all state changes to roster/services.py.
- Search and filtering on the shift list run server-side using Django ORM
  annotations so vacancy counts and filters are always accurate.
"""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Count, F, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from audit.models import AuditLog

from .forms import AssignVolunteerForm, CapacityForm, EventForm, ShiftForm
from .models import Announcement, Event, Shift, Signup, Zone
from .services import (
    _can_coordinate,
    approve_signup,
    assign_volunteer,
    cancel_signup,
    change_shift_capacity,
    mark_attendance,
    reject_signup,
    signup_for_shift,
    update_shift,
)


# ── Permission helpers ────────────────────────────────────────────────

def _require_organizer_or_admin(user):
    if not (user.is_organizer or user.is_admin_role or user.is_superuser):
        raise PermissionDenied("Only Organizers or Administrators can manage events.")


def _require_event_owner(user, event):
    if user.is_admin_role or user.is_superuser:
        return
    if user.is_organizer and event.organizer_id == user.pk:
        return
    raise PermissionDenied("You do not have permission to manage this event.")


def _require_coordinator(user):
    if not (
        user.is_organizer
        or user.is_zone_lead
        or user.is_admin_role
        or user.is_superuser
    ):
        raise PermissionDenied("Coordinator access is restricted.")


# ── Volunteer views ───────────────────────────────────────────────────

@login_required
def shift_list(request):
    """
    Upcoming published shifts with server-side search and filters:
      - q: keyword in event title, description, or zone name
      - zone: Zone ID
      - date: YYYY-MM-DD
      - only_open: '1' to hide full shifts
    """
    shifts = (
        Shift.objects.select_related("event", "event__zone", "event__organizer")
        .filter(
            status=Shift.Status.PUBLISHED,
            event__status=Event.Status.PUBLISHED,
        )
        .annotate(
            confirmed_count_ann=Count(
                "signups",
                filter=Q(signups__status=Signup.Status.CONFIRMED),
            )
        )
        .order_by("start_at")
    )

    q = request.GET.get("q", "").strip()
    zone_id = request.GET.get("zone", "").strip()
    date_str = request.GET.get("date", "").strip()
    only_open = request.GET.get("only_open", "").strip()

    if q:
        shifts = shifts.filter(
            Q(event__title__icontains=q)
            | Q(event__description__icontains=q)
            | Q(event__zone__name__icontains=q)
        )
    if zone_id.isdigit():
        shifts = shifts.filter(event__zone_id=int(zone_id))
    if date_str:
        shifts = shifts.filter(start_at__date=date_str)
    if only_open in ("1", "on", "true"):
        shifts = shifts.filter(confirmed_count_ann__lt=F("capacity"))

    # Map current user's signups by shift_id for button state
    user_signups = {
        s.shift_id: s
        for s in Signup.objects.filter(volunteer=request.user)
    }

    # Announcements for events where this user has an active signup
    active_event_ids = Signup.objects.filter(
        volunteer=request.user,
        status__in=[
            Signup.Status.CONFIRMED,
            Signup.Status.PENDING,
            Signup.Status.WAITLISTED,
        ],
    ).values_list("shift__event_id", flat=True)
    announcements = Announcement.objects.filter(
        event_id__in=active_event_ids
    ).select_related("event", "author")[:5]

    return render(
        request,
        "roster/shift_list.html",
        {
            "shifts": shifts,
            "zones": Zone.objects.order_by("name"),
            "user_signups": user_signups,
            "announcements": announcements,
            "q": q,
            "zone_id": zone_id,
            "date_str": date_str,
            "only_open": only_open,
        },
    )


@login_required
def my_schedule(request):
    """Volunteer's personal schedule and relevant event announcements."""
    signups = (
        Signup.objects.filter(volunteer=request.user)
        .select_related("shift", "shift__event", "shift__event__zone")
        .order_by("shift__start_at")
    )
    active_event_ids = signups.filter(
        status__in=[
            Signup.Status.CONFIRMED,
            Signup.Status.PENDING,
            Signup.Status.WAITLISTED,
        ]
    ).values_list("shift__event_id", flat=True)
    announcements = Announcement.objects.filter(
        event_id__in=active_event_ids
    ).select_related("event", "author")[:10]

    return render(
        request,
        "roster/my_schedule.html",
        {"signups": signups, "announcements": announcements},
    )


@login_required
@require_POST
def signup_action(request, shift_id):
    """Handle volunteer self-signup via service layer."""
    shift = get_object_or_404(Shift, pk=shift_id)
    idem_key = request.POST.get("idempotency_key") or None
    result = signup_for_shift(request.user, shift, idempotency_key=idem_key)
    if result.success:
        messages.success(request, result.message)
    else:
        messages.error(request, result.message)
    next_url = request.POST.get("next") or "roster:shift_list"
    return redirect(next_url)


@login_required
@require_POST
def cancel_signup_action(request, signup_id):
    """Handle signup cancellation; returns 403 if unauthorized."""
    signup = get_object_or_404(Signup, pk=signup_id)
    result = cancel_signup(request.user, signup)
    if not result.success:
        if "only cancel your own" in result.message.lower() or "not authorized" in result.message.lower():
            raise PermissionDenied(result.message)
        messages.error(request, result.message)
    else:
        messages.success(request, result.message)
    next_url = request.POST.get("next") or "roster:my_schedule"
    return redirect(next_url)


# ── Organizer views (Events & Shifts) ─────────────────────────────────

@login_required
def event_list(request):
    """List events owned by the Organizer (or all for Admin)."""
    _require_organizer_or_admin(request.user)
    events = Event.objects.select_related("zone", "organizer").prefetch_related("shifts")
    if not (request.user.is_admin_role or request.user.is_superuser):
        events = events.filter(organizer=request.user)
    return render(request, "roster/event_list.html", {"events": events.order_by("-created_at")})


@login_required
def event_create(request):
    """Create a new Event (Organizer or Admin only)."""
    _require_organizer_or_admin(request.user)
    if request.method == "POST":
        form = EventForm(request.POST)
        if form.is_valid():
            event = form.save(commit=False)
            event.organizer = request.user
            event.save()
            messages.success(request, f"Event '{event.title}' created.")
            return redirect("roster:event_list")
    else:
        form = EventForm()
    return render(request, "roster/event_form.html", {"form": form, "is_edit": False})


@login_required
def event_edit(request, event_id):
    """Edit an existing Event (owner Organizer or Admin only)."""
    event = get_object_or_404(Event, pk=event_id)
    _require_event_owner(request.user, event)
    if request.method == "POST":
        form = EventForm(request.POST, instance=event)
        if form.is_valid():
            form.save()
            messages.success(request, f"Event '{event.title}' updated.")
            return redirect("roster:event_list")
    else:
        form = EventForm(instance=event)
    return render(
        request,
        "roster/event_form.html",
        {"form": form, "event": event, "is_edit": True},
    )


@login_required
@require_POST
def event_publish(request, event_id):
    """Publish an Event and its draft shifts if desired, or just the Event."""
    event = get_object_or_404(Event, pk=event_id)
    _require_event_owner(request.user, event)
    event.status = Event.Status.PUBLISHED
    event.save()
    messages.success(request, f"Event '{event.title}' is now Published.")
    return redirect("roster:event_list")


@login_required
@require_POST
def event_cancel(request, event_id):
    """Cancel an Event and notify volunteers."""
    event = get_object_or_404(Event, pk=event_id)
    _require_event_owner(request.user, event)
    event.status = Event.Status.CANCELLED
    event.save()
    Announcement.objects.create(
        event=event,
        author=request.user,
        message=f"Event '{event.title}' has been cancelled.",
    )
    messages.warning(request, f"Event '{event.title}' cancelled.")
    return redirect("roster:event_list")


@login_required
def shift_create(request, event_id):
    """Add a Shift to an Event (owner Organizer or Admin only)."""
    event = get_object_or_404(Event, pk=event_id)
    _require_event_owner(request.user, event)
    if request.method == "POST":
        form = ShiftForm(request.POST)
        if form.is_valid():
            shift = form.save(commit=False)
            shift.event = event
            shift.save()
            messages.success(request, "Shift created.")
            return redirect("roster:event_list")
    else:
        form = ShiftForm()
    return render(
        request,
        "roster/shift_form.html",
        {"form": form, "event": event, "is_edit": False},
    )


@login_required
def shift_edit(request, shift_id):
    """Edit a Shift through the service layer (enforces CP-5 & announcements)."""
    shift = get_object_or_404(Shift.objects.select_related("event"), pk=shift_id)
    _require_event_owner(request.user, shift.event)
    if request.method == "POST":
        form = ShiftForm(request.POST, instance=shift)
        if form.is_valid():
            cd = form.cleaned_data
            result = update_shift(
                request.user,
                shift,
                start_at=cd["start_at"],
                end_at=cd["end_at"],
                capacity=cd["capacity"],
                status=cd["status"],
            )
            if result.success:
                messages.success(request, result.message)
                return redirect("roster:event_list")
            messages.error(request, result.message)
    else:
        form = ShiftForm(instance=shift)
    return render(
        request,
        "roster/shift_form.html",
        {"form": form, "event": shift.event, "shift": shift, "is_edit": True},
    )


# ── Coordinator dashboard & actions ───────────────────────────────────

@login_required
def coordinator_dashboard(request):
    """
    Per-shift roster, pending approvals, waitlist, over-capacity flags,
    and manual volunteer assignment, scoped by role.
    """
    _require_coordinator(request.user)

    shifts = (
        Shift.objects.select_related("event", "event__zone", "event__organizer")
        .prefetch_related("signups__volunteer", "signups__attendance")
        .order_by("start_at")
    )
    if request.user.is_admin_role or request.user.is_superuser:
        pass
    elif request.user.is_organizer:
        shifts = shifts.filter(event__organizer=request.user)
    elif request.user.is_zone_lead:
        shifts = shifts.filter(event__zone__lead=request.user)

    shift_cards = []
    for shift in shifts:
        all_signups = list(shift.signups.all())
        confirmed = [s for s in all_signups if s.status == Signup.Status.CONFIRMED]
        pending = [s for s in all_signups if s.status == Signup.Status.PENDING]
        waitlisted = [s for s in all_signups if s.status == Signup.Status.WAITLISTED]
        waitlist_ids = [s.pk for s in waitlisted]
        over_cap_resolved = bool(
            waitlisted
            and AuditLog.objects.filter(
                action="capacity_waitlist",
                target_id__in=waitlist_ids,
            ).exists()
        )
        shift_cards.append(
            {
                "shift": shift,
                "confirmed": confirmed,
                "pending": pending,
                "waitlisted": waitlisted,
                "over_cap_resolved": over_cap_resolved,
                "capacity_form": CapacityForm(initial={"capacity": shift.capacity}),
                "assign_form": AssignVolunteerForm(),
            }
        )

    return render(
        request,
        "roster/coordinator_dashboard.html",
        {"shift_cards": shift_cards},
    )


@login_required
@require_POST
def approve_signup_action(request, signup_id):
    """Approve a PENDING/WAITLISTED signup; 403 if unauthorized."""
    signup = get_object_or_404(Signup, pk=signup_id)
    result = approve_signup(request.user, signup)
    if not result.success:
        if "not authorized" in result.message.lower():
            raise PermissionDenied(result.message)
        messages.error(request, result.message)
    else:
        messages.success(request, result.message)
    return redirect("roster:coordinator_dashboard")


@login_required
@require_POST
def reject_signup_action(request, signup_id):
    """Reject a PENDING/WAITLISTED signup; 403 if unauthorized."""
    signup = get_object_or_404(Signup, pk=signup_id)
    result = reject_signup(request.user, signup)
    if not result.success:
        if "not authorized" in result.message.lower():
            raise PermissionDenied(result.message)
        messages.error(request, result.message)
    else:
        messages.info(request, result.message)
    return redirect("roster:coordinator_dashboard")


@login_required
@require_POST
def shift_capacity_action(request, shift_id):
    """Change shift capacity via service layer (enforces CP-5)."""
    shift = get_object_or_404(Shift, pk=shift_id)
    form = CapacityForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Invalid capacity value.")
        return redirect("roster:coordinator_dashboard")

    result = change_shift_capacity(request.user, shift, form.cleaned_data["capacity"])
    if not result.success:
        if "not authorized" in result.message.lower():
            raise PermissionDenied(result.message)
        messages.error(request, result.message)
    else:
        messages.success(request, result.message)
    return redirect("roster:coordinator_dashboard")


@login_required
@require_POST
def assign_volunteer_action(request, shift_id):
    """Manually assign a volunteer to a shift via service layer."""
    shift = get_object_or_404(Shift, pk=shift_id)
    if not _can_coordinate(request.user, shift):
        raise PermissionDenied("You are not authorized to assign volunteers here.")
    form = AssignVolunteerForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Please select a valid volunteer.")
        return redirect("roster:coordinator_dashboard")

    result = assign_volunteer(request.user, form.cleaned_data["volunteer"], shift)
    if result.success:
        messages.success(request, result.message)
    else:
        messages.error(request, result.message)
    return redirect("roster:coordinator_dashboard")


@login_required
@require_POST
def mark_attendance_action(request, signup_id):
    """Check in a confirmed volunteer."""
    signup = get_object_or_404(Signup, pk=signup_id)
    result = mark_attendance(request.user, signup)
    if not result.success:
        if "not authorized" in result.message.lower():
            raise PermissionDenied(result.message)
        messages.error(request, result.message)
    else:
        messages.success(request, result.message)
    return redirect("roster:coordinator_dashboard")
