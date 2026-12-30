# ADR-002: Relational Ledger Transactions & YugabyteDB / PostgreSQL Consistency

- **Status:** Accepted
- **Owner:** Core Data Infrastructure Team
- **Applies To:** `ledger-service`, `settlement-worker`, `refund-worker`, `reconciliation-cli`

## Context

Financial balance transitions must remain strictly serializable across regional failover events and concurrent webhook deliveries. While read-heavy analytics can run on read replicas, any ledger balance mutation, hold capture, or refund reversal must guarantee atomic double-entry posting (debit + credit sum to zero) with zero lost updates.

## Mandatory Database Standards

### 1. Explicit Transaction Boundaries & Isolation (Rule `DB-TX-01`)
1. All ledger mutations MUST execute inside an explicit database transaction (`BEGIN ... COMMIT` / context manager `with conn.transaction():`). Auto-commit writes across multiple tables are forbidden.
2. Financial balance mutations MUST run under `SERIALIZABLE` or `REPEATABLE READ` isolation with bounded retry handling for serialization conflict error code `40001` (PostgreSQL & YugabyteDB YSQL retryable conflict).
3. Retry loops for SQLSTATE `40001` MUST cap attempts at `max_retries = 3` with jittered exponential backoff (`50ms`, `150ms`, `350ms`) and surface a typed `SerializationConflictError` if exhausted.

### 2. Double-Entry Ledger Invariants (Rule `DB-LEDGER-02`)
1. Monetary amounts MUST be stored as exact integer minor units (`BIGINT amount_cents`) or fixed-precision `NUMERIC(18, 4)`—floating-point `FLOAT`/`DOUBLE` types for money are forbidden.
2. Every settlement or refund transaction MUST insert balanced debit and credit journal rows inside the same transaction as the `processed_webhooks` idempotency insert.
3. Unbounded `SELECT *` queries without explicit column lists and `LIMIT` clauses are prohibited on tables exceeding 100k rows.

### 3. Schema Migration Safety (Rule `DB-MIG-03`)
1. Production DDL changes MUST be backward-compatible (expand-and-contract pattern): never drop or rename a live column in the same release that removes application references.
2. New indexes on high-write ledger tables MUST use `CREATE INDEX CONCURRENTLY` outside transaction blocks to avoid locking active settlement traffic.
3. Any PR modifying `sql/` or database migrations MUST pass an automated release-gatekeeper migration safety check before merge.

## Operational Verification Checklist

- Confirm `EXPLAIN (ANALYZE, BUFFERS)` uses index scans on `(account_id, created_at)` and `idempotency_key`.
- Confirm connection pooling enforces `statement_timeout = '5s'` and `lock_timeout = '2s'` so stuck queries never exhaust database slots.
