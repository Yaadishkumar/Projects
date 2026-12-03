"""
seed_demo – management command to populate the database with synthetic data.

Usage:  python manage.py seed_demo

Design decisions:
- Idempotent: uses get_or_create everywhere, so running it twice is safe.
- All data is synthetic (fake names, example.com emails).
- The demo password is documented and intended for LOCAL use only.
- Creates overlapping shifts and a 1-seat-left shift for the last-seat
  demo scenario.
"""

from datetime import timedelta
import os

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from accounts.models import User
from roster.models import Announcement, Event, Shift, Signup, Zone


# ── Constants ─────────────────────────────────────────────────────────
# Used ONLY when DEBUG is True and DEMO_PASSWORD is not set in the environment.
LOCAL_DEV_DEFAULT_PASSWORD = "demo1234"

# Synthetic users: (username, email, role)
USERS = [
    ("admin1", "admin1@example.com", User.Role.ADMIN),
    ("org1", "org1@example.com", User.Role.ORGANIZER),
    ("org2", "org2@example.com", User.Role.ORGANIZER),
    ("zonelead1", "zonelead1@example.com", User.Role.ZONE_LEAD),
    ("zonelead2", "zonelead2@example.com", User.Role.ZONE_LEAD),
] + [
    (f"volunteer{i:02d}", f"volunteer{i:02d}@example.com", User.Role.VOLUNTEER)
    for i in range(1, 16)
]


class Command(BaseCommand):
    help = "Seed the database with synthetic demo data (idempotent)."

    def handle(self, *args, **options):
        demo_password = os.environ.get("DEMO_PASSWORD")
        if not demo_password:
            if settings.DEBUG:
                demo_password = LOCAL_DEV_DEFAULT_PASSWORD
                self.stdout.write(
                    self.style.WARNING(
                        "DEMO_PASSWORD not set; using local-only DEBUG=True default."
                    )
                )
            else:
                raise CommandError(
                    "DEMO_PASSWORD environment variable is required when DEBUG is False."
                )

        self.stdout.write("Seeding demo data …")

        # ── Users ─────────────────────────────────────────────────
        created_users = {}
        for username, email, role in USERS:
            user, created = User.objects.get_or_create(
                username=username,
                defaults={
                    "email": email,
                    "role": role,
                    "is_staff": role == User.Role.ADMIN,
                    "is_superuser": role == User.Role.ADMIN,
                },
            )
            if created:
                user.set_password(demo_password)
                user.save()
                self.stdout.write(f"  Created user: {username} ({role})")
            created_users[username] = user

        admin = created_users["admin1"]
        org1 = created_users["org1"]
        org2 = created_users["org2"]
        zl1 = created_users["zonelead1"]
        zl2 = created_users["zonelead2"]

        # ── Zones ─────────────────────────────────────────────────
        z1, _ = Zone.objects.get_or_create(name="Registration Desk", defaults={"lead": zl1})
        z2, _ = Zone.objects.get_or_create(name="Food Court", defaults={"lead": zl2})
        z3, _ = Zone.objects.get_or_create(name="Main Stage", defaults={"lead": zl1})

        # ── Events ────────────────────────────────────────────────
        base = timezone.now().replace(hour=9, minute=0, second=0, microsecond=0) + timedelta(days=3)

        e1, _ = Event.objects.get_or_create(
            title="Community Clean-Up Drive",
            defaults={
                "description": "City-wide clean-up event across three zones.",
                "organizer": org1, "zone": z1, "status": Event.Status.PUBLISHED,
            },
        )
        e2, _ = Event.objects.get_or_create(
            title="Food Distribution Camp",
            defaults={
                "description": "Weekend food distribution for underserved communities.",
                "organizer": org2, "zone": z2, "status": Event.Status.PUBLISHED,
            },
        )
        e3, _ = Event.objects.get_or_create(
            title="Charity Concert Setup",
            defaults={
                "description": "Volunteers needed for stage setup and teardown.",
                "organizer": org1, "zone": z3, "status": Event.Status.DRAFT,
            },
        )

        # ── Shifts ────────────────────────────────────────────────
        # Normal shifts
        shifts_data = [
            # event, start_offset_hours, duration_hours, capacity, status
            (e1, 0, 3, 5, Shift.Status.PUBLISHED),
            (e1, 3, 3, 5, Shift.Status.PUBLISHED),
            (e1, 6, 2, 4, Shift.Status.PUBLISHED),
            (e2, 0, 4, 6, Shift.Status.PUBLISHED),
            (e2, 4, 4, 6, Shift.Status.PUBLISHED),
            (e3, 0, 5, 8, Shift.Status.DRAFT),
            (e3, 5, 3, 4, Shift.Status.DRAFT),
        ]
        # Two OVERLAPPING shifts for overlap-rejection demo
        # Shift A: base+0 to base+3 (same as e1 shift 1)
        # Shift B: base+2 to base+5 (overlaps with shift A by 1 hour)
        shifts_data.append((e2, 2, 3, 5, Shift.Status.PUBLISHED))  # overlaps e1 shift 1

        # 1-seat-left shift for the last-seat demo
        shifts_data.append((e1, 8, 2, 1, Shift.Status.PUBLISHED))  # capacity=1

        created_shifts = []
        for event, offset_h, dur_h, cap, status in shifts_data:
            start = base + timedelta(hours=offset_h)
            end = start + timedelta(hours=dur_h)
            shift, _ = Shift.objects.get_or_create(
                event=event,
                start_at=start,
                end_at=end,
                defaults={"capacity": cap, "status": status},
            )
            created_shifts.append(shift)

        # ── Sample signups ────────────────────────────────────────
        # Put a few volunteers into shifts so the dashboard isn't empty.
        vols = [created_users[f"volunteer{i:02d}"] for i in range(1, 6)]
        for i, vol in enumerate(vols):
            shift = created_shifts[i % len(created_shifts)]
            if shift.status == Shift.Status.PUBLISHED:
                Signup.objects.get_or_create(
                    shift=shift,
                    volunteer=vol,
                    defaults={"status": Signup.Status.CONFIRMED},
                )

        # ── Sample announcement ───────────────────────────────────
        Announcement.objects.get_or_create(
            event=e1,
            message="Welcome! Shifts for the Clean-Up Drive are now open.",
            defaults={"author": org1},
        )

        self.stdout.write(self.style.SUCCESS("✓ Demo data seeded successfully."))
