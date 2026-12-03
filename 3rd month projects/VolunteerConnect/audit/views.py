"""
audit/views.py – read-only AuditLog viewer for Administrators.

Design decision (viva-ready):
- Only users with the ADMIN role (or superuser) can view the audit log.
  Non-admin users receive HTTP 403 PermissionDenied.
- No create/edit/delete routes exist; the view is strictly read-only.
"""

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.shortcuts import render

from .models import AuditLog


@login_required
def audit_log_list(request):
    """Read-only, filterable list of AuditLog entries (Admin only)."""
    if not (request.user.is_admin_role or request.user.is_superuser):
        raise PermissionDenied("Only Administrators can view the audit log.")

    logs = AuditLog.objects.select_related("actor").all()

    # Server-side filters
    result_filter = request.GET.get("result", "").strip()
    action_filter = request.GET.get("action", "").strip()
    target_filter = request.GET.get("target_type", "").strip()
    q = request.GET.get("q", "").strip()

    if result_filter:
        logs = logs.filter(result=result_filter)
    if action_filter:
        logs = logs.filter(action=action_filter)
    if target_filter:
        logs = logs.filter(target_type=target_filter)
    if q:
        logs = logs.filter(
            Q(action__icontains=q)
            | Q(reason__icontains=q)
            | Q(actor__username__icontains=q)
        )

    distinct_actions = (
        AuditLog.objects.values_list("action", flat=True)
        .distinct()
        .order_by("action")
    )
    distinct_targets = (
        AuditLog.objects.values_list("target_type", flat=True)
        .distinct()
        .order_by("target_type")
    )

    return render(
        request,
        "audit/audit_log_list.html",
        {
            "logs": logs[:200],  # cap for clean pagination/performance
            "result_filter": result_filter,
            "action_filter": action_filter,
            "target_filter": target_filter,
            "q": q,
            "distinct_actions": distinct_actions,
            "distinct_targets": distinct_targets,
            "result_choices": AuditLog.Result.choices,
        },
    )
