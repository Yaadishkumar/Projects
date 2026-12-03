# Signup State-Transition Diagram

```mermaid
stateDiagram-v2
    [*] --> CONFIRMED : Self-signup / Coordinator assign (seat free, no overlap)
    [*] --> PENDING : Created requiring approval

    PENDING --> CONFIRMED : Coordinator approves (seat free, no overlap)
    PENDING --> REJECTED : Coordinator rejects
    PENDING --> CANCELLED : Volunteer / Coordinator cancels

    CONFIRMED --> WAITLISTED : CP-5 Capacity reduced below confirmed count
    CONFIRMED --> CANCELLED : Volunteer / Coordinator cancels (triggers waitlist promotion)

    WAITLISTED --> CONFIRMED : Spot freed (cancel or capacity raise, no overlap) or Coordinator promotes
    WAITLISTED --> REJECTED : Coordinator rejects
    WAITLISTED --> CANCELLED : Volunteer / Coordinator cancels

    CANCELLED --> CONFIRMED : Volunteer re-signs up (reactivates same row)
```
