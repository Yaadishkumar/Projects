"""audit/tests.py – read-only audit log view permission & filter tests."""

from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from audit.models import AuditLog


class AuditViewTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_user(
            "admin_u", "a@example.com", "pass", role=User.Role.ADMIN
        )
        self.vol = User.objects.create_user(
            "vol_u", "v@example.com", "pass", role=User.Role.VOLUNTEER
        )
        AuditLog.objects.create(
            actor=self.vol,
            action="signup",
            target_type="Signup",
            target_id=1,
            result=AuditLog.Result.ACCEPTED,
            reason="Signed up",
        )
        AuditLog.objects.create(
            actor=self.vol,
            action="approve",
            target_type="Signup",
            target_id=1,
            result=AuditLog.Result.REJECTED,
            reason="Not authorized",
        )

    def test_non_admin_cannot_view_audit_log(self):
        self.client.force_login(self.vol)
        resp = self.client.get(reverse("audit:log_list"))
        self.assertEqual(resp.status_code, 403)

    def test_admin_can_filter_audit_log(self):
        self.client.force_login(self.admin)
        resp = self.client.get(reverse("audit:log_list"), {"result": "REJECTED"})
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Not authorized")
        self.assertNotContains(resp, "Signed up")
