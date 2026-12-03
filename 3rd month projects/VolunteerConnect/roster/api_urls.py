"""roster API URL patterns – live polling endpoint."""

from django.urls import path

from . import api_views

app_name = "roster_api"

urlpatterns = [
    path("shifts/live/", api_views.live_shifts_api, name="live_shifts"),
]
