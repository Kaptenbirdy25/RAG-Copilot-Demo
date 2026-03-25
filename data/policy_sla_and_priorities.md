---
doc_type: policy
domain: support
version: 1.1
effective_date: 2026-01-20
owner: Support Ops
status: active
---

# SLA & Priority Policy

## Overview
All support requests are assigned a priority (P0–P3). The priority determines:
- Time to first response
- Update cadence
- Escalation path

This policy applies regardless of channel (email/chat/ticket), but response times are bounded by support hours unless the request qualifies as a critical incident.

## Priority definitions
### P0 — Critical incident
- Widespread outage, major functionality down, security breach, or data loss affecting multiple customers.
- Immediate response required, may trigger on-call.

### P1 — High impact
- Severe degradation or a key workflow broken for an important customer segment.
- Workaround unavailable or unacceptable.

### P2 — Medium impact
- Partial degradation, non-critical feature broken, limited customer impact.
- Workaround exists.

### P3 — Low impact / informational
- Questions, minor issues, documentation requests, feature requests.

## SLA targets (time to first response)
- **P0:** 30 minutes (24/7 on-call may apply)
- **P1:** 4 business hours
- **P2:** 1 business day
- **P3:** 2 business days

> “Business hours” means **09:00–17:00 CET Mon–Fri** (see policy_support_hours.md).

## Update cadence (while investigating)
- **P0:** every 60 minutes (or upon major change)
- **P1:** every 4 business hours
- **P2:** daily (business days)
- **P3:** as needed / when progress occurs

## Escalation rules
Escalate to engineering if:
- P0/P1 confirmed OR likely
- Customer reports data loss, security incident, payments blocked
- No meaningful progress after 1 update cycle for P1

## Customer communication guidelines
- Keep updates factual; avoid speculation.
- If root cause unknown, say what is known, what is being done, and next update time.
- Do not include sensitive data in customer-visible updates (see policy_data_privacy_and_pii.md).
