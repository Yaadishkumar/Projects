"""
roster admin – register all roster models in Django admin.

Design: Inline Shift editing inside Event admin for a smoother UX.
Signup admin is read-friendly with list filters by status.
"""

from django.contrib import admin

from .models import Announcement, Attendance, Event, Shift, Signup, Zone


@admin.register(Zone)
class ZoneAdmin(admin.ModelAdmin):
    list_display = ("name", "lead", "created_at")
    search_fields = ("name",)


class ShiftInline(admin.TabularInline):
    """Show shifts inline on the Event edit page."""
    model = Shift
    extra = 1


@admin.register(Event)
class EventAdmin(admin.ModelAdmin):
    list_display = ("title", "organizer", "zone", "status", "created_at")
    list_filter = ("status", "zone")
    search_fields = ("title",)
    inlines = [ShiftInline]


@admin.register(Shift)
class ShiftAdmin(admin.ModelAdmin):
    list_display = ("__str__", "start_at", "end_at", "capacity", "status")
    list_filter = ("status", "event__zone")


@admin.register(Signup)
class SignupAdmin(admin.ModelAdmin):
    list_display = ("volunteer", "shift", "status", "approved_by", "created_at")
    list_filter = ("status",)
    search_fields = ("volunteer__username",)


@admin.register(Attendance)
class AttendanceAdmin(admin.ModelAdmin):
    list_display = ("signup", "checked_in_at", "marked_by")


@admin.register(Announcement)
class AnnouncementAdmin(admin.ModelAdmin):
    list_display = ("event", "author", "message", "created_at")
    list_filter = ("event",)
