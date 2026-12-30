"""Dual-backend PostgreSQL/YugabyteDB + SQLite Relational Policy & Decision Ledger.

Blends structured SQL governance gates (policy rules, PR verdicts, trace rows, token
benchmarks) with Meko's unstructured semantic memory, knowledge base, and traces.
"""

from __future__ import annotations

import json
import os
import re
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class PolicyRule:
    rule_id: str
    category: str
    severity: str
    title: str
    requirement: str
    source_kind: str
    meko_ref_id: str | None = None


DEFAULT_RULES: list[PolicyRule] = [
    PolicyRule(
        rule_id="SEC-HMAC-01",
        category="security",
        severity="critical",
        title="Constant-time HMAC-SHA256 webhook verification",
        requirement="Verify X-Ledger-Signature over raw body bytes using hmac.compare_digest; fail closed if secret missing.",
        source_kind="knowledge_base",
        meko_ref_id="ADR-001-webhook-auth-idempotency.md",
    ),
    PolicyRule(
        rule_id="DATA-IDEMP-02",
        category="reliability",
        severity="critical",
        title="Atomic PostgreSQL/YugabyteDB ON CONFLICT idempotency",
        requirement="Deduplicate webhooks via INSERT ... ON CONFLICT (idempotency_key) DO NOTHING RETURNING id inside an explicit transaction.",
        source_kind="knowledge_base",
        meko_ref_id="ADR-001-webhook-auth-idempotency.md",
    ),
    PolicyRule(
        rule_id="DB-LEDGER-02",
        category="data_integrity",
        severity="high",
        title="Exact integer minor-unit money accounting",
        requirement="Store and compute monetary amounts as integer amount_cents or Decimal; never use float() for currency.",
        source_kind="knowledge_base",
        meko_ref_id="ADR-002-yugabyte-postgres-transactions.md",
    ),
    PolicyRule(
        rule_id="API-ERR-01",
        category="observability",
        severity="high",
        title="Bounded timeout & structured JSON error contract",
        requirement="Set explicit timeout <= 15s on downstream calls and return structured JSON {error_code, message, request_id, retryable}.",
        source_kind="knowledge_base",
        meko_ref_id="ADR-003-api-rate-limits-observability.md",
    ),
    PolicyRule(
        rule_id="SEC-REPLAY-04",
        category="security",
        severity="critical",
        title="Fail-closed webhook timestamp skew guard (<= 300s)",
        requirement="Reject X-Ledger-Timestamp older or newer than 300 seconds before signature acceptance to stop replay attacks.",
        source_kind="promoted_memory",
        meko_ref_id="pending-promotion",
    ),
]


@dataclass
class PolicyEvaluation:
    passed: bool
    rules_checked: int
    rules_passed: int
    violations: list[dict[str, str]]
    passed_rule_ids: list[str]


def evaluate_code_against_policies(
    code: str,
    rules: list[PolicyRule] | None = None,
) -> PolicyEvaluation:
    """Deterministic static & semantic policy auditor for payment webhook handlers."""
    active_rules = rules or DEFAULT_RULES
    violations: list[dict[str, str]] = []
    passed_ids: list[str] = []

    for rule in active_rules:
        ok = True
        detail = ""
        if rule.rule_id == "SEC-HMAC-01":
            has_const_time = "hmac.compare_digest" in code
            uses_raw_eq = bool(re.search(r"signature\s*==|expected_sig\s*==", code))
            if not has_const_time or uses_raw_eq:
                ok = False
                detail = "Missing hmac.compare_digest() or uses non-constant-time signature comparison."
        elif rule.rule_id == "DATA-IDEMP-02":
            has_on_conflict = bool(re.search(r"ON\s+CONFLICT\s*\(\s*idempotency_key\s*\)\s*DO\s+NOTHING", code, re.I))
            has_select_race = bool(re.search(r"SELECT\s+.*FROM\s+processed_webhooks", code, re.I)) and not has_on_conflict
            if not has_on_conflict or has_select_race:
                ok = False
                detail = "Missing atomic INSERT ... ON CONFLICT (idempotency_key) DO NOTHING deduplication."
        elif rule.rule_id == "DB-LEDGER-02":
            uses_float_money = bool(re.search(r"float\s*\([^)]*amount", code, re.I))
            has_cents = "amount_cents" in code or "Decimal(" in code
            if uses_float_money or not has_cents:
                ok = False
                detail = "Monetary math uses float() or omits integer amount_cents / Decimal."
        elif rule.rule_id == "API-ERR-01":
            has_contract = "error_code" in code and "retryable" in code
            has_timeout = "timeout=" in code
            if not has_contract or not has_timeout:
                ok = False
                detail = "Missing structured JSON error contract (error_code, retryable) or explicit timeout."
        elif rule.rule_id == "SEC-REPLAY-04":
            has_ts_guard = ("X-Ledger-Timestamp" in code or "timestamp" in code) and (
                "300" in code or "MAX_SKEW_SECONDS" in code
            )
            if not has_ts_guard:
                ok = False
                detail = "Missing fail-closed <= 300s X-Ledger-Timestamp replay window guard (promoted team rule)."

        if ok:
            passed_ids.append(rule.rule_id)
        else:
            violations.append(
                {
                    "rule_id": rule.rule_id,
                    "severity": rule.severity,
                    "title": rule.title,
                    "source_kind": rule.source_kind,
                    "meko_ref_id": rule.meko_ref_id or "",
                    "detail": detail,
                }
            )

    return PolicyEvaluation(
        passed=len(violations) == 0,
        rules_checked=len(active_rules),
        rules_passed=len(passed_ids),
        violations=violations,
        passed_rule_ids=passed_ids,
    )


class PolicyLedgerStore:
    """Relational Policy & Decision Ledger.

    Uses live PostgreSQL / YugabyteDB when DATABASE_URL is provided and psycopg is
    installed, and falls back seamlessly to local SQLite with identical table schema.
    """

    def __init__(self, database_url: str | None = None, sqlite_path: str | Path = ":memory:") -> None:
        self.database_url = database_url or os.environ.get("DATABASE_URL")
        self.backend = "sqlite"
        self._pg_conn = None
        self._sq_conn = None

        if self.database_url and self.database_url.startswith(("postgres://", "postgresql://")):
            try:
                import psycopg  # type: ignore

                self._pg_conn = psycopg.connect(self.database_url, autocommit=True)
                self.backend = "postgresql"
            except Exception:
                self.backend = "sqlite"

        if self.backend == "sqlite":
            path_str = str(sqlite_path)
            if path_str != ":memory:":
                Path(path_str).parent.mkdir(parents=True, exist_ok=True)
            self._sq_conn = sqlite3.connect(path_str)
            self._sq_conn.row_factory = sqlite3.Row

        self.init_schema()

    def close(self) -> None:
        if self._pg_conn is not None:
            self._pg_conn.close()
        if self._sq_conn is not None:
            self._sq_conn.close()

    def _exec(self, sql: str, params: tuple[Any, ...] = ()) -> None:
        if self.backend == "postgresql":
            assert self._pg_conn is not None
            pg_sql = sql.replace("?", "%s")
            with self._pg_conn.cursor() as cur:
                cur.execute(pg_sql, params)
        else:
            assert self._sq_conn is not None
            self._sq_conn.execute(sql, params)
            self._sq_conn.commit()

    def _fetchall(self, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        if self.backend == "postgresql":
            assert self._pg_conn is not None
            pg_sql = sql.replace("?", "%s")
            with self._pg_conn.cursor() as cur:
                cur.execute(pg_sql, params)
                cols = [d.name for d in cur.description] if cur.description else []
                return [dict(zip(cols, row)) for row in cur.fetchall()]
        assert self._sq_conn is not None
        cur = self._sq_conn.execute(sql, params)
        return [dict(r) for r in cur.fetchall()]

    def init_schema(self) -> None:
        stmts = [
            """CREATE TABLE IF NOT EXISTS policy_rules (
                rule_id TEXT PRIMARY KEY,
                category TEXT NOT NULL,
                severity TEXT NOT NULL,
                title TEXT NOT NULL,
                requirement TEXT NOT NULL,
                source_kind TEXT NOT NULL,
                meko_ref_id TEXT,
                active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )""",
            """CREATE TABLE IF NOT EXISTS pr_reviews (
                pr_id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                author_agent TEXT NOT NULL,
                reviewer_agent TEXT NOT NULL,
                session_mode TEXT NOT NULL,
                status TEXT NOT NULL,
                rules_checked INTEGER NOT NULL,
                rules_passed INTEGER NOT NULL,
                violations_json TEXT NOT NULL,
                meko_conv_id TEXT,
                artifact_sha256 TEXT,
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP
            )""",
            """CREATE TABLE IF NOT EXISTS decision_traces (
                trace_id TEXT PRIMARY KEY,
                pr_id TEXT NOT NULL,
                step_order INTEGER NOT NULL,
                agent_id TEXT NOT NULL,
                tool_role TEXT NOT NULL,
                action TEXT NOT NULL,
                verdict TEXT NOT NULL,
                reasoning TEXT NOT NULL,
                plan_json TEXT NOT NULL,
                meko_conv_id TEXT,
                meko_message_id TEXT,
                meko_citations TEXT NOT NULL,
                prompt_tokens INTEGER NOT NULL,
                completion_tokens INTEGER NOT NULL,
                latency_ms INTEGER NOT NULL,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            )""",
            """CREATE TABLE IF NOT EXISTS token_benchmarks (
                bench_id TEXT PRIMARY KEY,
                pr_id TEXT NOT NULL,
                step_name TEXT NOT NULL,
                agent_id TEXT NOT NULL,
                baseline_tokens INTEGER NOT NULL,
                meko_tokens INTEGER NOT NULL,
                tokens_saved INTEGER NOT NULL,
                reduction_pct REAL NOT NULL,
                baseline_passed INTEGER NOT NULL,
                meko_passed INTEGER NOT NULL,
                recorded_at TEXT DEFAULT CURRENT_TIMESTAMP
            )""",
        ]
        for stmt in stmts:
            self._exec(stmt)

    def upsert_policy_rule(self, rule: PolicyRule) -> None:
        self._exec(
            """INSERT INTO policy_rules (rule_id, category, severity, title, requirement, source_kind, meko_ref_id, active)
               VALUES (?, ?, ?, ?, ?, ?, ?, 1)
               ON CONFLICT (rule_id) DO UPDATE SET
                   category = excluded.category,
                   severity = excluded.severity,
                   title = excluded.title,
                   requirement = excluded.requirement,
                   source_kind = excluded.source_kind,
                   meko_ref_id = excluded.meko_ref_id,
                   active = 1""",
            (
                rule.rule_id,
                rule.category,
                rule.severity,
                rule.title,
                rule.requirement,
                rule.source_kind,
                rule.meko_ref_id,
            ),
        )

    def seed_default_rules(self) -> list[PolicyRule]:
        for rule in DEFAULT_RULES:
            self.upsert_policy_rule(rule)
        return DEFAULT_RULES

    def list_policy_rules(self) -> list[dict[str, Any]]:
        return self._fetchall("SELECT * FROM policy_rules WHERE active = 1 ORDER BY rule_id")

    def upsert_pr_review(
        self,
        *,
        pr_id: str,
        title: str,
        author_agent: str,
        reviewer_agent: str,
        session_mode: str,
        status: str,
        evaluation: PolicyEvaluation,
        meko_conv_id: str | None = None,
        artifact_sha256: str | None = None,
    ) -> None:
        self._exec(
            """INSERT INTO pr_reviews
               (pr_id, title, author_agent, reviewer_agent, session_mode, status,
                rules_checked, rules_passed, violations_json, meko_conv_id, artifact_sha256)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT (pr_id) DO UPDATE SET
                   status = excluded.status,
                   rules_checked = excluded.rules_checked,
                   rules_passed = excluded.rules_passed,
                   violations_json = excluded.violations_json,
                   meko_conv_id = excluded.meko_conv_id,
                   artifact_sha256 = excluded.artifact_sha256""",
            (
                pr_id,
                title,
                author_agent,
                reviewer_agent,
                session_mode,
                status,
                evaluation.rules_checked,
                evaluation.rules_passed,
                json.dumps(evaluation.violations),
                meko_conv_id,
                artifact_sha256,
            ),
        )

    def insert_decision_trace(
        self,
        *,
        trace_id: str,
        pr_id: str,
        step_order: int,
        agent_id: str,
        tool_role: str,
        action: str,
        verdict: str,
        reasoning: str,
        plan: list[str],
        meko_conv_id: str | None,
        meko_message_id: str | None,
        meko_citations: list[dict[str, Any]],
        prompt_tokens: int,
        completion_tokens: int,
        latency_ms: int,
    ) -> None:
        self._exec(
            """INSERT INTO decision_traces
               (trace_id, pr_id, step_order, agent_id, tool_role, action, verdict,
                reasoning, plan_json, meko_conv_id, meko_message_id, meko_citations,
                prompt_tokens, completion_tokens, latency_ms)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT (trace_id) DO UPDATE SET
                   verdict = excluded.verdict,
                   meko_message_id = excluded.meko_message_id,
                   prompt_tokens = excluded.prompt_tokens""",
            (
                trace_id,
                pr_id,
                step_order,
                agent_id,
                tool_role,
                action,
                verdict,
                reasoning,
                json.dumps(plan),
                meko_conv_id,
                meko_message_id,
                json.dumps(meko_citations),
                prompt_tokens,
                completion_tokens,
                latency_ms,
            ),
        )

    def insert_token_benchmark(
        self,
        *,
        bench_id: str,
        pr_id: str,
        step_name: str,
        agent_id: str,
        baseline_tokens: int,
        meko_tokens: int,
        tokens_saved: int,
        reduction_pct: float,
        baseline_passed: bool,
        meko_passed: bool,
    ) -> None:
        self._exec(
            """INSERT INTO token_benchmarks
               (bench_id, pr_id, step_name, agent_id, baseline_tokens, meko_tokens,
                tokens_saved, reduction_pct, baseline_passed, meko_passed)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT (bench_id) DO UPDATE SET
                   baseline_tokens = excluded.baseline_tokens,
                   meko_tokens = excluded.meko_tokens,
                   tokens_saved = excluded.tokens_saved,
                   reduction_pct = excluded.reduction_pct""",
            (
                bench_id,
                pr_id,
                step_name,
                agent_id,
                baseline_tokens,
                meko_tokens,
                tokens_saved,
                reduction_pct,
                1 if baseline_passed else 0,
                1 if meko_passed else 0,
            ),
        )

    def export_snapshot(self) -> dict[str, Any]:
        return {
            "backend": self.backend,
            "policy_rules": self.list_policy_rules(),
            "pr_reviews": self._fetchall("SELECT * FROM pr_reviews ORDER BY pr_id"),
            "decision_traces": self._fetchall("SELECT * FROM decision_traces ORDER BY pr_id, step_order"),
            "token_benchmarks": self._fetchall("SELECT * FROM token_benchmarks ORDER BY bench_id"),
        }
