---
doc_type: policy
domain: security
version: 1.3
effective_date: 2026-01-20
owner: Security
status: active
---

# Data Privacy & PII Policy

## Goal
Protect customer and user data. Minimize sensitive data exposure in tickets, logs, and internal communications.

## What is PII?
Examples include:
- Full name + direct identifier (email, phone, address)
- Government IDs (passport, national ID)
- Payment card details
- Authentication secrets (API keys, passwords, tokens)
- Any data that can uniquely identify a person when combined

## Rules for tickets and internal messages
### Do
- Use account IDs or internal customer IDs instead of emails when possible
- Mask sensitive fields:
  - Emails: `er***@domain.com`
  - Tokens: `sk-...last4`
  - Cards: `**** **** **** 1234`
- Link to secure systems instead of pasting raw data

### Do not
- Paste raw API keys, passwords, or access tokens
- Paste full payment card numbers
- Share customer data in public channels
- Upload sensitive attachments without approval

## Logging rules
- Logs should never store raw secrets or full PII.
- If logging user inputs, apply masking before writing logs.

## Handling customer-provided sensitive data
If a customer provides a secret (e.g., API key) in a message:
1. Ask them to rotate it immediately
2. Delete/avoid copying it into tickets
3. Store minimal reference and escalate to Security if needed

## Approved customer wording (examples)
- Swedish: **"Av säkerhetsskäl kan vi inte hantera API-nycklar i klartext. Vänligen rotera nyckeln och dela inte hemligheter i supportärendet."**
- English: **"For security reasons, please do not share API keys or secrets in plain text. Rotate the key and avoid posting sensitive data in the ticket."**
