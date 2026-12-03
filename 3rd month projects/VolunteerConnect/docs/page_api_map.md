# Page & API Map

| URL | Method | Name | Auth / Role | Purpose |
|---|---|---|---|---|
| `/accounts/login/` | GET, POST | `accounts:login` | Public | User login |
| `/accounts/logout/` | POST | `accounts:logout` | Authenticated | User logout |
| `/accounts/register/` | GET, POST | `accounts:register` | Public | Volunteer-only registration |
| `/` | GET | `roster:shift_list` | Authenticated | Upcoming shifts + search/filters (`q`, `zone`, `date`, `only_open`) + live polling |
| `/my-schedule/` | GET | `roster:my_schedule` | Authenticated | Volunteer's signups + announcements |
| `/shifts/<id>/signup/` | POST | `roster:signup_action` | Authenticated | Calls `signup_for_shift` |
| `/signups/<id>/cancel/` | POST | `roster:cancel_signup` | Owner or Coordinator | Calls `cancel_signup` (403 if unauthorized) |
| `/events/` | GET | `roster:event_list` | Organizer / Admin | List managed events |
| `/events/create/` | GET, POST | `roster:event_create` | Organizer / Admin | Create event |
| `/events/<id>/edit/` | GET, POST | `roster:event_edit` | Event Owner / Admin | Edit event |
| `/events/<id>/publish/` | POST | `roster:event_publish` | Event Owner / Admin | Publish event |
| `/events/<id>/cancel/` | POST | `roster:event_cancel` | Event Owner / Admin | Cancel event + Announcement |
| `/events/<id>/shifts/create/` | GET, POST | `roster:shift_create` | Event Owner / Admin | Add shift to event |
| `/shifts/<id>/edit/` | GET, POST | `roster:shift_edit` | Event Owner / Admin | Edit shift via `update_shift` |
| `/coordinator/` | GET | `roster:coordinator_dashboard` | Organizer / Zone Lead / Admin | Per-shift roster, approvals, waitlist, CP-5 flags, live polling |
| `/signups/<id>/approve/` | POST | `roster:approve_signup` | Scoped Coordinator | Calls `approve_signup` |
| `/signups/<id>/reject/` | POST | `roster:reject_signup` | Scoped Coordinator | Calls `reject_signup` |
| `/signups/<id>/attendance/` | POST | `roster:mark_attendance` | Scoped Coordinator | Calls `mark_attendance` |
| `/shifts/<id>/capacity/` | POST | `roster:shift_capacity` | Scoped Coordinator | Calls `change_shift_capacity` (CP-5) |
| `/shifts/<id>/assign/` | POST | `roster:assign_volunteer` | Scoped Coordinator | Calls `assign_volunteer` |
| `/audit/` | GET | `audit:log_list` | Admin only | Read-only filterable audit log |
| `/api/shifts/live/` | GET | `roster_api:live_shifts` | Authenticated (401 JSON if not) | Role-scoped JSON headcounts + `server_time_hms` for 5s polling |
| `/admin/` | GET, POST | Django Admin | Staff / Admin | Manage users, roles, zones, and inspect read-only AuditLog |
