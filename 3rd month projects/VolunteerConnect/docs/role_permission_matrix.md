# Role–Permission Matrix

All permissions are enforced **server-side** in views, API endpoints, and `roster/services.py`. Unauthorized requests return **HTTP 403** (`401` JSON on `/api/shifts/live/` when unauthenticated).

| Capability | Volunteer | Organizer | Zone Lead | Administrator |
|---|:---:|:---:|:---:|:---:|
| Register self (forced to Volunteer) | ✅ | — | — | — |
| Browse & filter published shifts | ✅ | ✅ | ✅ | ✅ |
| Sign up for published shift | ✅ | ✅ | ✅ | ✅ |
| Cancel **own** signup | ✅ | ✅ | ✅ | ✅ |
| Cancel **another's** signup | ❌ (403) | ✅ (own event) | ✅ (own zone) | ✅ |
| View "My Schedule" & announcements | ✅ | ✅ | ✅ | ✅ |
| Create / edit / publish / cancel Event | ❌ (403) | ✅ (own events) | ❌ (403) | ✅ (all) |
| Create / edit Shift | ❌ (403) | ✅ (own events) | ❌ (403) | ✅ (all) |
| View Coordinator Dashboard | ❌ (403) | ✅ (own events) | ✅ (own zone) | ✅ (all) |
| Approve / reject Signups | ❌ (403) | ✅ (own events) | ✅ (own zone) | ✅ (all) |
| Change Shift Capacity (CP-5) | ❌ (403) | ✅ (own events) | ✅ (own zone) | ✅ (all) |
| Manually assign Volunteer | ❌ (403) | ✅ (own events) | ✅ (own zone) | ✅ (all) |
| Mark Attendance check-in | ❌ (403) | ✅ (own events) | ✅ (own zone) | ✅ (all) |
| View Read-Only Audit Log (`/audit/`) | ❌ (403) | ❌ (403) | ❌ (403) | ✅ |
| Django Admin (users, roles, zones) | ❌ | ❌ | ❌ | ✅ |
