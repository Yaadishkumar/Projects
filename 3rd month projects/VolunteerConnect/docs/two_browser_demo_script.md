# Two-Browser Live Demo Script

**Setup:**
- Start the server: `python manage.py runserver`
- **Browser A (Volunteer):** Open a normal window, log in as `volunteer06` / `demo1234`, and stay on **Upcoming Shifts** (`/`).
- **Browser B (Organizer):** Open an Incognito/Private window, log in as `org1` / `demo1234`, and open **Coordinator Dashboard** (`/coordinator/`).

---

### State Change 1 — `T+00:00` — Last-Seat Signup
1. In **Browser A** (`volunteer06`), find the **1-seat-left** shift under *Community Clean-Up Drive* and click **Sign Up**.
2. **Observe:**
   - Browser A shows `"Signed up successfully!"` and the shift now shows `Full`.
   - Within **5 seconds** (next poll tick), **Browser B** updates `0 / 1 confirmed (1 vacancies)` → `1 / 1 confirmed (0 vacancies)` and updates `"Last updated hh:mm:ss"` without refreshing the page.

### State Change 2 — `T+00:20` — Capacity Reduction (CP-5 Policy)
1. In **Browser B** (`org1`), pick a shift on *Community Clean-Up Drive* that has 2+ confirmed volunteers (or add `volunteer07` via **Assign Volunteer** first), then change **Capacity** to `1` and click **Update Capacity**.
2. **Observe:**
   - No signup rows are deleted. The most recently confirmed volunteer is moved to **Waitlist**, and the badge **`Over-capacity resolved by waitlist`** appears.
   - In **Browser A**, reload or check **Upcoming Shifts / My Schedule** to see the auto-generated **Schedule Announcement**, and watch the live headcount update within 5 seconds.

### State Change 3 — `T+00:40` — Cancellation & Automatic Waitlist Promotion
1. In **Browser B** (`org1`), click **Remove** next to the confirmed volunteer on that waitlisted shift (or have that volunteer click **Cancel** in Browser A).
2. **Observe:**
   - In the same database transaction, the waitlisted volunteer is automatically promoted to **Confirmed** (`1 / 1 confirmed`), and the live headcount updates in both browsers within 5 seconds.
   - *(Optional bonus)* Stop the Django server in the terminal and wait 10 seconds (2 failed polls) to show the `"Connection lost - data may be stale"` banner appear, then restart the server to watch it clear automatically.
