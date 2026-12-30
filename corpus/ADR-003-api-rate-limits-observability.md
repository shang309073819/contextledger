# ADR-003: API Rate Limiting, Error Contracts & Decision Observability

- **Status:** Accepted
- **Owner:** API Platform & SRE Team
- **Applies To:** All external HTTP APIs, internal RPC handlers, and autonomous AI agent tools

## Context

As engineering teams adopt autonomous coding agents (Claude Code, Cursor, Codex) and automated review pipelines, API handlers are created and modified much faster than manual SRE review cycles. Standardizing error contracts, timeout budgets, and observability fields ensures every service behaves predictably under load and every automated decision can be audited within two minutes.

## Mandatory Service Standards

### 1. Deterministic Error Contracts (Rule `API-ERR-01`)
1. All HTTP errors MUST return `application/json` with fields: `error_code`, `message`, `request_id`, and `retryable` (boolean).
2. Internal stack traces, SQL table names, and upstream hostnames MUST NEVER be leaked in HTTP 4xx/5xx responses.
3. External downstream HTTP calls (including third-party payment APIs and MCP endpoints) MUST specify explicit connect and read timeouts (`timeout <= 15s`); infinite/default-null timeouts are prohibited.

### 2. Bounded Rate Limiting & Circuit Breaking (Rule `API-RL-02`)
1. Public webhook and refund endpoints MUST enforce per-partner token-bucket rate limits and reject oversized request bodies (`> 256 KB`) with HTTP `413 Payload Too Large` before signature parsing.
2. Retry logic on outbound calls MUST only retry idempotent requests or requests carrying an explicit `Idempotency-Key` header on HTTP `429`, `502`, `503`, `504`.

### 3. Machine-Verifiable Agent Observability (Rule `OBS-TRACE-03`)
1. Automated coding and review agents operating on production repositories MUST record structured decision traces including: `agent_id`, `policy_refs`, `reasoning`, `plan`, `token_usage`, and `verdict`.
2. High-impact state transitions (`PR_BLOCKED`, `PR_APPROVED`, `MIGRATION_GATE_PASSED`) MUST emit a SHA-256 hashed audit artifact stored in the team's shared context engine so auditors can verify decision provenance without reconstructing ephemeral chat histories.
