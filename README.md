# ContextLedger

**One governed memory for every coding agent — shared ADLC context, PostgreSQL/YugabyteDB policy gates, 2-minute decision traces, closed-loop self-learning gap repair, and verified token benchmarks built on Meko.**

[![CI](https://github.com/shang309073819/contextledger/actions/workflows/ci.yml/badge.svg)](https://github.com/shang309073819/contextledger/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-0f766e.svg)](LICENSE)
[![Live Demo](https://img.shields.io/badge/Live%20Dashboard-GitHub%20Pages-0f766e)](https://shang309073819.github.io/contextledger/)

- **Live 2-Minute Decision Trace Inspector:** https://shang309073819.github.io/contextledger/
- **Walkthrough Video & Pitch Deck (Release v0.1.0):** https://github.com/shang309073819/contextledger/releases/tag/v0.1.0
- **Hackathon Track:** ContextCon: Remember Everything (YugabyteDB × Meko) — *Challenge 1: One Memory, Every Coding Agent*

---

## The Problem

Engineering teams now run multiple coding agents simultaneously—**Claude Code** for architecture, **Cursor** for implementation, and **Codex** for automated security review—yet every tool keeps isolated context:

1. **Standards drift across tools:** A security catch made by one coding agent during PR #141 dies inside that session. The next morning, a different agent in a fresh session opens PR #142 and repeats the exact same vulnerability.
2. **Prompt-stuffing token burn:** Passing full ADRs, postmortems, and prior transcripts across every agent turn scales quadratically in token cost.
3. **Opaque agent decisions:** Raw logs show *what* happened, never *which ADR, promoted memory, SQL policy row, or reasoning chain* caused a PR block or merge approval.

## How ContextLedger Solves It

ContextLedger pairs **all 7 pillars of Meko Cloud** (17 live MCP primitives) with a **PostgreSQL / YugabyteDB YSQL Policy & Decision Ledger** and a **stdio MCP server** that any coding agent can attach to directly:

```mermaid
flowchart LR
    A[Claude Code<br/>claude-architect] -->|MCP| M[(Meko Cloud Datapack<br/>KB + Memory + Traces + Artifacts)]
    B[Cursor<br/>cursor-builder] -->|MCP| M
    C[Codex<br/>codex-auditor] -->|memory_promote| M
    D[Release Gatekeeper<br/>trace & resume] -->|conversation_get| M

    C --> P[(PostgreSQL / YugabyteDB<br/>Policy & Decision Ledger)]
    D --> P
    M -->|selflearning_query_log<br/>selflearning_verify| S[Self-Learning Gap Repair]
    M -->|track_token_usage| T[Verified Token Benchmark<br/>tiktoken o200k_base]
    M -->|artifact_put SHA-256| V[2-Minute Web Inspector<br/>& CLI Verifier]
```

## Verified Live Meko Cloud Results

Every number below comes directly from a live, cryptographically hashed execution against **`https://mcp.mekodata.ai/mcp`** (zero mocks, independently verifiable via `contextledger verify-evidence docs/data/live_evidence.json` or WebCrypto SHA-256 in the live dashboard):

| Metric | Result (Live Meko Cloud Run `cl-20261230-070442-1438df`) |
|---|---|
| **Meko Datapack** | `contextledger-payments-adlc` (`d942aae0-31eb-4efc-a0e7-c72bbb8ee272`) |
| **Live MCP Calls Executed** | **57 live calls** across **17 Meko primitives** |
| **Learn Once, Apply Everywhere** | `codex-auditor` promoted `SEC-REPLAY-04` (`4af127a0-ec66-4643-a333-e4150d561f3e`) → fresh `cursor-builder` session recalled it with **`0.9993` rerank score** |
| **PR #142 First-Pass Policy Compliance** | Baseline (Isolated Session): **4/5 (`BLOCKED`)** → Meko Shared Context: **5/5 (`APPROVED_FIRST_PASS`)** |
| **Trace-and-Resume + Artifacts** | `release-gatekeeper` resumed paused PR #141 via `conversation_get` & verified SHA-256 audit bundle roundtrip (`artifact_put` + `artifact_get`) |
| **Self-Learning Gap Repair (`selflearning_verify`)** | Undocumented EU GDPR rule jumped **`mid` (`0.5248`) → `high` (`0.8273`)**, official Meko outcome: **`improved`** after uploading `ADR-004` |
| **Verified Input Token Reduction (`tiktoken:o200k_base`)** | **15,925 → 2,545 tokens (`-84.02%`, `6.26x` efficiency)** across 6 ADLC turns, metered live via `track_token_usage` |
| **Canonical Evidence SHA-256** | `dbb58e7e6a09110a77df9e33b48c2aa77d224c53b1fcfe4fe0d155d59980c99c` |

### All 17 Meko Cloud Primitives Exercised Live

- **Workspace & Knowledge Base:** `datapack_create`, `datapack_describe`, `knowledgebase_upload_document` (S3 presigned POST), `knowledgebase_document_status`, `knowledgebase_search`
- **Collective Memory:** `memory_add`, `memory_promote`, `context_search`
- **Decision Traces & Resume:** `conversation_create`, `conversation_add_message` (with structured `reasoning` + `plan`), `conversation_get`
- **Immutable Audit Artifacts:** `artifact_put`, `artifact_get`
- **Token Metering:** `track_token_usage`
- **Closed-Loop Self-Learning:** `selflearning_status`, `selflearning_query_log`, `selflearning_verify`

---

## Quickstart (Reproduce or Inspect in 60 Seconds)

### 1. Install & Run Automated Tests
```bash
git clone https://github.com/shang309073819/contextledger.git
cd contextledger
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pytest -v
```

### 2. Verify Cryptographic Integrity & Inspect the 2-Minute Decision Trace
```bash
contextledger verify-evidence docs/data/live_evidence.json
contextledger inspect-trace docs/data/live_evidence.json --pr PR-141
contextledger inspect-trace docs/data/live_evidence.json --pr PR-142
```

### 3. Run Live Against Your Own Meko Cloud (or Local Open-Source Meko)
```bash
# Option A: Meko Cloud (Free tier at https://cloud.mekodata.ai)
export MEKO_CLOUD_URL="https://mcp.mekodata.ai/mcp"
export MEKO_CLOUD_API_KEY="your_meko_api_key"
contextledger run-live --corpus-dir corpus --output docs/data/live_evidence.json

# Option B: Local open-source Meko (http://127.0.0.1:7777/mcp)
contextledger run-live --mcp-url http://127.0.0.1:7777/mcp --corpus-dir corpus --output /tmp/local_evidence.json
```

### 4. Blend Live PostgreSQL / YugabyteDB YSQL Policy Ledger (Optional)
```bash
docker compose up -d postgres
pip install -e ".[postgres]"
export DATABASE_URL="postgresql://contextledger:contextledger_dev@127.0.0.1:5432/contextledger"
contextledger run-live --database-url "$DATABASE_URL" --corpus-dir corpus --output /tmp/pg_evidence.json
```
When `DATABASE_URL` is omitted, ContextLedger automatically runs against an identical relational SQLite mirror so tests and demos work out of the box.

### 5. Connect ContextLedger MCP Server to Claude Code / Cursor / Codex
```json
{
  "mcpServers": {
    "contextledger": {
      "command": "contextledger",
      "args": ["mcp"]
    }
  }
}
```
Exposed MCP tools: `audit_pr_code`, `list_active_policies`, `explain_pr_decision`, and `verify_audit_evidence`.

---

## Project Structure

- `src/contextledger/meko_client.py` — Streamable-HTTP MCP JSON-RPC 2.0 client (S3 presigned KB upload, index polling, SSE parsing)
- `src/contextledger/agents.py` — 4-agent ADLC lifecycle (`claude-architect`, `cursor-builder`, `codex-auditor`, `release-gatekeeper`), A/B token benchmark, and self-learning gap repair
- `src/contextledger/policy_store.py` — Dual-backend PostgreSQL/YugabyteDB + SQLite relational policy ledger & deterministic code auditor
- `src/contextledger/tokenizer.py` — Exact `tiktoken:o200k_base` token accounting, cost delta, and canonical SHA-256 hashing
- `src/contextledger/mcp_server.py` — Stdio JSON-RPC 2.0 MCP server for coding agents
- `sql/schema.sql` — PostgreSQL 15+ / YugabyteDB YSQL DDL (`policy_rules`, `pr_reviews`, `decision_traces`, `token_benchmarks`)
- `corpus/` — Engineering ADRs (`ADR-001`..`ADR-004`) and `POSTMORTEM-014`
- `docs/` — Static GitHub Pages 2-Minute Decision Trace & Benchmark Inspector

## License

MIT — built by [Daniel Chen](https://shang309073819.github.io/).
