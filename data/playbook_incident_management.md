---
doc_type: playbook
domain: incidents
version: 1.0
effective_date: 2026-01-20
owner: Platform Ops
status: active
---

# Playbook: Incident Management

## When to declare an incident
Declare an incident when:
- Service unavailable for multiple customers (likely P0)
- Security event suspected/confirmed
- Data loss risk
- Payment processing failures at scale

## Roles
- **Incident Commander (IC):** owns coordination and timeline
- **Comms:** customer/internal updates
- **Ops/Eng:** investigation and mitigation
- **Scribe:** notes and timestamps

## Lifecycle
1. Detect & declare
2. Triage and assign priority
3. Mitigate (stop the bleeding)
4. Recover
5. Post-incident review (PIR)

## Communication cadence
- P0: update every 60 minutes (or when major change)
- P1: update every 4 business hours
Use factual statements only; avoid speculation.

## Post-incident review (PIR)
Within 5 business days:
- timeline
- root cause
- contributing factors
- customer impact
- action items with owners and due dates
