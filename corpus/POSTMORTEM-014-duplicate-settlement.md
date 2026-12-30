# Postmortem-014: Duplicate Settlement Credit During Processor Retry Burst

- **Incident ID:** INC-2026-014
- **Severity:** Sev-2
- **Duration:** 19 minutes
- **Impact:** 14 duplicate settlement ledger entries ($4,820 total, fully reversed via reconciliation)

## Root Cause Summary

During a regional DNS blip on 2026-11-18, an external payment processor retried 14 webhook deliveries within 400 milliseconds. Although the service checked `SELECT id FROM processed_webhooks WHERE idempotency_key = $1`, two concurrent worker processes passed the `SELECT` check simultaneously before either committed its `INSERT`, resulting in double-posted ledger credits.

A secondary contributing factor was developer tooling drift: a coding assistant in a separate IDE generated the new refund endpoint from an outdated local prompt snippet instead of consulting the latest team standards, omitting `ON CONFLICT (idempotency_key) DO NOTHING` and using floating-point arithmetic (`float(payload["amount"])`) for settlement reconciliation.

## Corrective Actions Completed

1. Replaced all `SELECT`-then-`INSERT` webhook checks with atomic `INSERT ... ON CONFLICT (idempotency_key) DO NOTHING RETURNING id` inside explicit `SERIALIZABLE` transactions.
2. Added `BIGINT amount_cents` enforcement to CI static checks.
3. Mandated a single shared context datapack across all team coding agents (Claude Code, Cursor, Codex) so architectural fixes discovered in any PR review are promoted immediately into collective knowledge.
