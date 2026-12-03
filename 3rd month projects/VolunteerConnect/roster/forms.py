"""
roster/forms.py – validated ModelForms and action forms.

Design decision (viva-ready):
- Forms validate shape and basic constraints (e.g. end_at > start_at,
  capacity >= 0) before the view delegates state changes to services.py.
- Using datetime-local HTML5 inputs makes scheduling intuitive without
  needing a heavy JS datepicker library.
"""

from django import forms

from accounts.models import User
from .models import Event, Shift


class EventForm(forms.ModelForm):
    """Create or edit an Event."""

    class Meta:
        model = Event
        fields = ("title", "description", "zone", "status")
        widgets = {
            "description": forms.Textarea(attrs={"rows": 3}),
        }


class ShiftForm(forms.ModelForm):
    """Create or edit a Shift within an Event."""

    class Meta:
        model = Shift
        fields = ("start_at", "end_at", "capacity", "status")
        widgets = {
            "start_at": forms.DateTimeInput(
                attrs={"type": "datetime-local"},
                format="%Y-%m-%dT%H:%M",
            ),
            "end_at": forms.DateTimeInput(
                attrs={"type": "datetime-local"},
                format="%Y-%m-%dT%H:%M",
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in ("start_at", "end_at"):
            self.fields[field].input_formats = ["%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"]

    def clean(self):
        cleaned = super().clean()
        start = cleaned.get("start_at")
        end = cleaned.get("end_at")
        if start and end and end <= start:
            raise forms.ValidationError("Shift end time must be after start time.")
        return cleaned


class CapacityForm(forms.Form):
    """Form for changing shift capacity."""

    capacity = forms.IntegerField(min_value=0, label="New Capacity")


class AssignVolunteerForm(forms.Form):
    """Form for coordinators to manually assign a volunteer to a shift."""

    volunteer = forms.ModelChoiceField(
        queryset=User.objects.filter(role=User.Role.VOLUNTEER).order_by("username"),
        empty_label="-- Select volunteer --",
    )
