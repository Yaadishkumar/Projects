"""
roster/api_views.py – JSON endpoint for 5-second live polling.

Design decisions (viva-ready):
- Returns HTTP 401 JSON (instead of redirecting to /accounts/login/) when
  unauthenticated, so the browser fetch() loop detects auth loss cleanly.
- Scoped by role:
  - ADMIN: all shifts
  - ORGANIZER: shifts belonging to events they organize
  - ZONE_LEAD: shifts in zones they lead
  - VOLUNTEER: published shifts of published events
- Uses a single annotated query (no N+1 queries per shift).
"""

from django.db.models import Count, Q
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.http import require_GET

from .models import Event, Shift, Signup


@require_GET
def live_shifts_api(request):
    """GET /api/shifts/live/ – return live headcounts and server timestamp."""
    if not request.user.is_authenticated:
        return JsonResponse({"error": "Authentication required."}, status=401)

    shifts = (
        Shift.objects.select_related("event", "event__zone")
        .annotate(
            confirmed_count_ann=Count(
                "signups",
                filter=Q(signups__status=Signup.Status.CONFIRMED),
            )
        )
        .order_by("start_at")
    )

    user = request.user
    if user.is_admin_role or user.is_superuser:
        pass
    elif user.is_organizer:
        shifts = shifts.filter(event__organizer=user)
    elif user.is_zone_lead:
        shifts = shifts.filter(event__zone__lead=user)
    else:
        # Volunteer: only published shifts of published events
        shifts = shifts.filter(
            status=Shift.Status.PUBLISHED,
            event__status=Event.Status.PUBLISHED,
        )

    now = timezone.now()
    payload = []
    for s in shifts:
        filled = s.confirmed_count_ann
        vacancies = max(0, s.capacity - filled)
        payload.append(
            {
                "id": s.pk,
                "event_title": s.event.title,
                "zone": s.event.zone.name,
                "status": s.status,
                "filled": filled,
                "capacity": s.capacity,
                "vacancies": vacancies,
            }
        )

    return JsonResponse(
        {
            "server_timestamp": now.isoformat(),
            "server_time_hms": timezone.localtime(now).strftime("%H:%M:%S"),
            "shifts": payload,
        }
    )
