"""
VolunteerConnect – Root URL configuration.

Design: each app has its own urls.py for clean separation.
Custom error handlers (403, 404, 500) render friendly pages without
exposing stack traces or secrets.
"""

from django.contrib import admin
from django.shortcuts import render
from django.urls import include, path


def custom_403(request, exception=None):
    return render(request, "403.html", status=403)


def custom_404(request, exception=None):
    return render(request, "404.html", status=404)


def custom_500(request):
    return render(request, "500.html", status=500)


handler403 = custom_403
handler404 = custom_404
handler500 = custom_500

urlpatterns = [
    path("admin/", admin.site.urls),
    path("accounts/", include("accounts.urls")),
    path("", include("roster.urls")),
    path("audit/", include("audit.urls")),
    path("api/", include("roster.api_urls")),
]
