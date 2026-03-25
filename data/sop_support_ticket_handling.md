---
doc_type: sop
domain: support
version: 1.0
effective_date: 2026-01-20
owner: Support
status: active
---

# SOP: Support Ticket Handling

## Objective
Ensure consistent triage, accurate prioritization, and high-quality customer communication.

## Step 1 — Intake & triage
- Confirm request type: bug, incident, billing, feature request, how-to
- Identify impact and assign priority (see policy_sla_and_priorities.md)
- Check for duplicates and link related tickets

## Step 2 — Reproduce / validate
- Attempt to reproduce issue in a safe environment
- Gather required info:
  - Account ID
  - Timestamps
  - Steps to reproduce
  - Expected vs actual behavior

## Step 3 — Communicate early
- Send an initial response quickly with:
  - Acknowledgement
  - Clarifying questions (if needed)
  - Next steps and expected timeline

## Step 4 — Escalate when needed
Escalate to engineering when:
- P0/P1 confirmed or suspected
- Security/privacy risk
- Blocking revenue or many customers
Provide:
- Priority
- Summary
- Repro steps
- Logs/metrics references (no PII)

## Step 5 — Resolution & closure
- Confirm fix/workaround with customer
- Document root cause and resolution summary
- Tag ticket properly (category + priority + component)
- Close with a final message and links to documentation where relevant

## Templates (short)
### Swedish acknowledgement
"Hej! Tack för att du hör av dig. Vi undersöker detta och återkommer senast [tidpunkt]."

### English acknowledgement
"Thanks for reaching out. We’re looking into this and will update you by [time]."
