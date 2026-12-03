"""
accounts admin – register the custom User in Django admin.

Design: use Django's built-in UserAdmin so the password-change form,
permissions, and groups still work; just add the role field.
"""

from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from .models import User


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    list_display = ("username", "email", "role", "is_active", "is_staff")
    list_filter = ("role", "is_active", "is_staff")
    # Add the role field to the "Personal info" section of the edit form.
    fieldsets = BaseUserAdmin.fieldsets + (
        ("Application Role", {"fields": ("role",)}),
    )
    add_fieldsets = BaseUserAdmin.add_fieldsets + (
        ("Application Role", {"fields": ("role",)}),
    )
