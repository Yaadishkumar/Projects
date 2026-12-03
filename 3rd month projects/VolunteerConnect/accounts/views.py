"""
accounts/views.py – authentication views (register, login, logout).
"""

from django.contrib import messages
from django.contrib.auth import login
from django.shortcuts import redirect, render

from .forms import VolunteerRegisterForm


def register_view(request):
    """Register a new volunteer account and log them in."""
    if request.user.is_authenticated:
        return redirect("roster:shift_list")

    if request.method == "POST":
        form = VolunteerRegisterForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            messages.success(request, "Welcome! Your volunteer account is ready.")
            return redirect("roster:shift_list")
    else:
        form = VolunteerRegisterForm()

    return render(request, "accounts/register.html", {"form": form})
