"""roster URL patterns."""

from django.urls import path

from . import views

app_name = "roster"

urlpatterns = [
    # Volunteer pages
    path("", views.shift_list, name="shift_list"),
    path("my-schedule/", views.my_schedule, name="my_schedule"),
    path("shifts/<int:shift_id>/signup/", views.signup_action, name="signup_action"),
    path("signups/<int:signup_id>/cancel/", views.cancel_signup_action, name="cancel_signup"),

    # Organizer pages
    path("events/", views.event_list, name="event_list"),
    path("events/create/", views.event_create, name="event_create"),
    path("events/<int:event_id>/edit/", views.event_edit, name="event_edit"),
    path("events/<int:event_id>/publish/", views.event_publish, name="event_publish"),
    path("events/<int:event_id>/cancel/", views.event_cancel, name="event_cancel"),
    path("events/<int:event_id>/shifts/create/", views.shift_create, name="shift_create"),
    path("shifts/<int:shift_id>/edit/", views.shift_edit, name="shift_edit"),

    # Coordinator dashboard & actions
    path("coordinator/", views.coordinator_dashboard, name="coordinator_dashboard"),
    path("signups/<int:signup_id>/approve/", views.approve_signup_action, name="approve_signup"),
    path("signups/<int:signup_id>/reject/", views.reject_signup_action, name="reject_signup"),
    path("signups/<int:signup_id>/attendance/", views.mark_attendance_action, name="mark_attendance"),
    path("shifts/<int:shift_id>/capacity/", views.shift_capacity_action, name="shift_capacity"),
    path("shifts/<int:shift_id>/assign/", views.assign_volunteer_action, name="assign_volunteer"),
]
