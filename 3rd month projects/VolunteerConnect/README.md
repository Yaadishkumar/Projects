# VolunteerConnect – Live Shift Planner

*College Mini Project (Cybernaut SRS 10, Django)*

A multi-role Django roster and live coordination portal that prevents overlapping volunteer assignments, enforces shift capacity atomically, maintains an append-only audit trail, and updates headcounts live via 5-second short polling.

---

## Tech Stack
- **Backend:** Python 3.11+, Django 5.x / 6.x
- **Frontend:** Django Templates + Vanilla JavaScript (no heavy frontend framework)
- **Database:** PostgreSQL via `DATABASE_URL` (recommended), with SQLite fallback for quick local runs
- **Live Updates:** Short polling every 5 seconds against `GET /api/shifts/live/` with `"Last updated hh:mm:ss"` and automatic `"Connection lost - data may be stale"` banner after 2 consecutive failures
- **Config:** Environment variables via `django-environ` (`.env`)

> **Important Note on SQLite vs PostgreSQL:**  
> SQLite ignores `select_for_update()` row-level locking. The quick local setup works with SQLite, **but the concurrent last-seat race demo and `ConcurrentLastSeatTests` require PostgreSQL** (`DATABASE_URL`).

---

## Quick Setup (Clean Machine)

### 1. Create and activate a virtual environment
```bash
python -m venv venv
# Windows (PowerShell):
.\venv\Scripts\Activate.ps1
# Linux / macOS:
source venv/bin/activate
```

### 2. Install dependencies
```bash
pip install -r requirements.txt
```

### 3. Configure environment variables
Copy `.env.example` to `.env` and set a local `SECRET_KEY`:
```bash
cp .env.example .env
```
For **SQLite** (quick local run), leave `DATABASE_URL=` blank.  
For **PostgreSQL** (required for row-level locking / concurrency demo):
```env
DATABASE_URL=postgres://postgres:yourpassword@localhost:5432/volunteerconnect
```

### 4. Run migrations & seed demo data
```bash
python manage.py migrate
python manage.py seed_demo
```
`seed_demo` is idempotent and creates 20 synthetic users, 3 zones, 3 events, and 10 shifts (including two overlapping shifts and a 1-seat shift).

### 5. Run the development server
```bash
python manage.py runserver
```
Open `http://127.0.0.1:8000/` in your browser.

### 6. Run tests
```bash
python manage.py test --verbosity 2
```
*(With SQLite, `ConcurrentLastSeatTests.test_concurrent_last_seat_race` is skipped with a clear message; run with `DATABASE_URL` pointing to PostgreSQL to execute it.)*

---

## Demo Accounts (Local Use Only)
All seeded accounts share the local password: **`demo1234`**

| Username | Role | Scope |
|---|---|---|
| `admin1` | Administrator | Full access, Django Admin (`/admin/`), Audit Log (`/audit/`) |
| `org1` | Organizer | Owns *Community Clean-Up Drive* & *Charity Concert Setup* |
| `org2` | Organizer | Owns *Food Distribution Camp* |
| `zonelead1` | Zone Lead | Leads *Registration Desk* & *Main Stage* |
| `zonelead2` | Zone Lead | Leads *Food Court* |
| `volunteer01` … `volunteer15` | Volunteer | Self-signup, My Schedule, Announcements |

---

## Documentation (`docs/`)
- [ER Diagram (Mermaid)](docs/er_diagram.md)
- [Role–Permission Matrix](docs/role_permission_matrix.md)
- [Signup State-Transition Diagram](docs/signup_state_diagram.md)
- [Page & API Map](docs/page_api_map.md)
- [Two-Browser Live Demo Script](docs/two_browser_demo_script.md)
