# ADR-001: Payment Webhook Authentication & Idempotency Standard

- **Status:** Accepted
- **Owner:** Platform Payments Architecture Group
- **Applies To:** All inbound HTTP webhook endpoints (`settlement`, `refund`, `chargeback`, `payout`)
- **Review Cadence:** Quarterly and after every Sev-1/Sev-2 payment incident

## Context

Our settlement gateway receives asynchronous HTTP POST callbacks from three external payment processors across multiple regions. Webhooks traverse public networks and are subject to at-least-once delivery semantics, network jitter, automatic retries during downstream timeouts, and occasional replay probes from misconfigured proxies or malicious actors.

Historical outages occurred when different coding assistants implemented inconsistent verification logic across microservices: one service used naive string equality (`==`) on HMAC digests, another accepted unsigned payloads when an environment variable was unset, and a third performed a non-atomic `SELECT` followed by `INSERT` that allowed duplicate balance credits during concurrent retries.

## Mandatory Engineering Standards

### 1. Cryptographic Signature Verification (Rule `SEC-HMAC-01`)
1. Every webhook endpoint MUST verify the `X-Ledger-Signature` header using HMAC-SHA256 over the raw, unparsed request body bytes before JSON decoding.
2. Comparison MUST use constant-time comparison (`hmac.compare_digest` in Python, `crypto.timingSafeEqual` in Node.js, `subtle.ConstantTimeCompare` in Go). Plain `==` or `!=` string checks are strictly prohibited.
3. Missing webhook secrets MUST fail closed with HTTP `500` during startup configuration validation—never silently bypass verification in staging or production.

### 2. Transactional Idempotency Keys (Rule `DATA-IDEMP-02`)
1. Every mutating webhook MUST require a non-empty `X-Idempotency-Key` header (UUIDv4 or processor event ID, max 128 chars).
2. Deduplication MUST be enforced atomically in the relational ledger database (PostgreSQL / YugabyteDB YSQL) using a unique constraint and `INSERT INTO processed_webhooks (...) VALUES (...) ON CONFLICT (idempotency_key) DO NOTHING RETURNING id`.
3. Application-level `SELECT`-then-`INSERT` checks or in-memory Python dicts/LRU caches are strictly prohibited because horizontal replicas and retry storms race across pods.
4. When a duplicate key is detected, the handler MUST return HTTP `200 OK` with `{"status": "already_processed"}` without mutating any ledger balance or emitting duplicate downstream events.

### 3. Structured Audit Trail (Rule `OBS-AUDIT-03`)
1. Every accepted or rejected webhook MUST emit a structured audit record containing `event_id`, `idempotency_key`, `signature_valid`, `http_status`, and `decision_reason`.
2. Raw authorization headers, HMAC secrets, and cardholder PANs MUST NEVER appear in application logs or exception tracebacks.

## Consequences

- Slight increase in initial handler boilerplate (roughly 25 lines of shared middleware), eliminated completely when coding agents reuse the canonical `verify_webhook_request()` helper.
- Zero double-credit incidents under simulated 50-concurrency retry bursts against PostgreSQL and YugabyteDB.
- Automated code review gates reject any PR touching `webhooks/` that omits constant-time HMAC verification or atomic `ON CONFLICT` deduplication.
