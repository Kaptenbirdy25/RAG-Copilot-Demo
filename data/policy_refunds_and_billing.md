---
doc_type: policy
domain: billing
version: 1.0
effective_date: 2026-01-20
owner: Finance Ops
status: active
---

# Refunds & Billing Policy

## Principles
Refund decisions must be consistent and auditable. All refunds require:
- A ticket with context and evidence
- The refund reason category
- Approval according to thresholds

## Refund-eligible cases (approved)
Refunds may be issued when:
1. **Billing error** (incorrect plan/price applied)
2. **Duplicate charge**
3. **Charge after cancellation** (system error)
4. **Service unavailable** due to verified P0 incident with material impact (case-by-case)

## Not eligible by default
Refunds are generally **not** issued for:
- “Didn’t like the product”
- Misconfiguration by customer
- Usage-based charges that match logs/metrics
- Feature gaps or “expected behavior”

## Partial refunds / credits
When appropriate, prefer:
- Service credits
- Partial refund aligned with impact duration

## Approval matrix
- < €100: Support Lead approval
- €100–€1000: Finance Ops approval
- > €1000: CFO delegate approval

## Required ticket fields
- Customer name + account ID (no unnecessary PII)
- Invoice ID / transaction ID
- Refund reason category
- Evidence (screenshots, logs references, billing system record)
- Decision + approver

## Customer-facing wording (approved)
- Swedish: **"Vi kan hjälpa till att utreda debiteringen. Återbetalning kan bli aktuell vid t.ex. feldebitering eller dubbeldebitering."**
- English: **"We can investigate the charge. Refunds may apply for billing errors or duplicate charges, subject to review."**
