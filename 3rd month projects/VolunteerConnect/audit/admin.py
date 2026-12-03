"""
audit admin – read-only AuditLog view.

Design: all fields are read-only and both add/delete permissions are
removed so the admin cannot tamper with the audit trail.
"""

from django.contrib import admin

from .models import AuditLog


@admin.register(AuditLog)
class AuditLogAdmin(admin.ModelAdmin):
    list_display = ("timestamp", "actor", "action", "target_type", "target_id", "result")
    list_filter = ("result", "action", "target_type")
    search_fields = ("action", "reason", "actor__username")
    readonly_fields = [f.name for f in AuditLog._meta.get_fields() if hasattr(f, "name")]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
