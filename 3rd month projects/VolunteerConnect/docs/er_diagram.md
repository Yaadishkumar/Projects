# Entity-Relationship Diagram

```mermaid
erDiagram
    User ||--o{ Zone : "leads (optional)"
    User ||--o{ Event : "organizes"
    User ||--o{ Signup : "volunteers"
    User ||--o{ Signup : "approves (optional)"
    User ||--o{ Attendance : "marks"
    User ||--o{ Announcement : "authors"
    User ||--o{ AuditLog : "actor (optional)"

    Zone ||--o{ Event : "contains"
    Event ||--o{ Shift : "schedules"
    Event ||--o{ Announcement : "publishes"
    Shift ||--o{ Signup : "has"
    Signup ||--o| Attendance : "checked_in"

    User {
        bigint id PK
        string username
        string email
        string role "VOLUNTEER | ORGANIZER | ZONE_LEAD | ADMIN"
        datetime created_at
        datetime updated_at
    }
    Zone {
        bigint id PK
        string name UK
        bigint lead_id FK
    }
    Event {
        bigint id PK
        string title
        bigint organizer_id FK
        bigint zone_id FK
        string status "DRAFT | PUBLISHED | CANCELLED"
    }
    Shift {
        bigint id PK
        bigint event_id FK
        datetime start_at
        datetime end_at
        int capacity
        string status "DRAFT | PUBLISHED | CANCELLED"
    }
    Signup {
        bigint id PK
        bigint shift_id FK
        bigint volunteer_id FK
        string status "PENDING | CONFIRMED | WAITLISTED | CANCELLED | REJECTED"
        bigint approved_by_id FK
        string idempotency_key
    }
    Attendance {
        bigint id PK
        bigint signup_id FK
        datetime checked_in_at
        bigint marked_by_id FK
    }
    Announcement {
        bigint id PK
        bigint event_id FK
        bigint author_id FK
        text message
        datetime created_at
    }
    AuditLog {
        bigint id PK
        bigint actor_id FK
        string action
        string target_type
        bigint target_id
        json old_state
        json new_state
        string result "ACCEPTED | REJECTED"
        text reason
        datetime timestamp
    }
```
