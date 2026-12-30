"""Lightweight stdio JSON-RPC 2.0 MCP server exposing ContextLedger governance tools.

Connect Claude Code, Cursor, or Codex directly to ContextLedger to audit PR code
against the PostgreSQL/SQLite Policy Ledger, inspect 2-minute decision traces,
and cryptographically verify Meko audit bundles.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from .policy_store import DEFAULT_RULES, PolicyLedgerStore, evaluate_code_against_policies
from .tokenizer import sha256_canonical

SERVER_INFO = {"name": "contextledger-mcp", "version": "0.1.0"}

TOOLS_SPEC = [
    {
        "name": "audit_pr_code",
        "description": "Audit a Python payment webhook handler against active PostgreSQL/Meko team policy gates (SEC-HMAC-01, DATA-IDEMP-02, DB-LEDGER-02, API-ERR-01, SEC-REPLAY-04).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "code": {"type": "string", "description": "Python source code of the PR handler to audit."},
                "pr_id": {"type": "string", "description": "Optional PR identifier (e.g. PR-143)."},
            },
            "required": ["code"],
        },
    },
    {
        "name": "list_active_policies",
        "description": "List all active engineering governance rules stored in the relational Policy Ledger along with their Meko provenance references.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "explain_pr_decision",
        "description": "Produce a 2-minute human-readable audit explanation of why agents blocked, resumed, or approved a PR from a ContextLedger evidence bundle.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "evidence_path": {"type": "string", "description": "Path to live_evidence.json"},
                "pr_id": {"type": "string", "description": "PR ID to explain (e.g. PR-141 or PR-142)."},
            },
            "required": ["evidence_path", "pr_id"],
        },
    },
    {
        "name": "verify_audit_evidence",
        "description": "Cryptographically verify the canonical SHA-256 digest of a ContextLedger Meko evidence bundle.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "evidence_path": {"type": "string", "description": "Path to live_evidence.json"},
            },
            "required": ["evidence_path"],
        },
    },
]


class ContextLedgerMCPServer:
    def __init__(self, store: PolicyLedgerStore | None = None) -> None:
        self.store = store or PolicyLedgerStore()
        self.store.seed_default_rules()

    def handle_request(self, req: dict[str, Any]) -> dict[str, Any] | None:
        req_id = req.get("id")
        method = req.get("method", "")
        params = req.get("params") or {}

        if method == "notifications/initialized":
            return None
        if method == "initialize":
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "protocolVersion": "2025-03-26",
                    "capabilities": {"tools": {}},
                    "serverInfo": SERVER_INFO,
                },
            }
        if method == "tools/list":
            return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS_SPEC}}
        if method == "tools/call":
            name = params.get("name")
            args = params.get("arguments") or {}
            try:
                payload = self._dispatch_tool(name, args)
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "content": [{"type": "text", "text": json.dumps(payload, indent=2)}],
                        "isError": False,
                    },
                }
            except Exception as exc:
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "content": [{"type": "text", "text": json.dumps({"error": str(exc)})}],
                        "isError": True,
                    },
                }
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": -32601, "message": f"Method not found: {method}"},
        }

    def _dispatch_tool(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        if name == "audit_pr_code":
            ev = evaluate_code_against_policies(args["code"], DEFAULT_RULES)
            return {
                "pr_id": args.get("pr_id", "PR-ADHOC"),
                "verdict": "APPROVED" if ev.passed else "BLOCKED",
                "rules_checked": ev.rules_checked,
                "rules_passed": ev.rules_passed,
                "passed_rule_ids": ev.passed_rule_ids,
                "violations": ev.violations,
            }
        if name == "list_active_policies":
            return {"backend": self.store.backend, "policies": self.store.list_policy_rules()}
        if name == "explain_pr_decision":
            raw = json.loads(Path(args["evidence_path"]).read_text(encoding="utf-8"))
            ev = raw["evidence"]
            pr_id = args["pr_id"]
            steps = [s for s in ev.get("decision_timeline", []) if s["pr_id"] == pr_id]
            return {
                "pr_id": pr_id,
                "datapack_id": ev["meko_environment"]["datapack_id"],
                "step_count": len(steps),
                "timeline": [
                    {
                        "step": s["step_order"],
                        "agent": s["agent_id"],
                        "role": s["tool_role"],
                        "verdict": s["verdict"],
                        "reasoning": s["reasoning"],
                        "meko_conversation_id": s["meko_conversation_id"],
                        "tokens_meko_vs_baseline": f"{s['prompt_tokens_meko']} vs {s['prompt_tokens_baseline']} (-{s['reduction_pct']}%)",
                    }
                    for s in steps
                ],
                "evidence_sha256": raw.get("evidence_sha256"),
            }
        if name == "verify_audit_evidence":
            raw = json.loads(Path(args["evidence_path"]).read_text(encoding="utf-8"))
            expected = raw.get("evidence_sha256", "")
            actual = sha256_canonical(raw["evidence"])
            return {"valid": expected == actual, "expected_sha256": expected, "computed_sha256": actual}
        raise ValueError(f"Unknown tool: {name}")

    def serve_stdio(self) -> None:
        for line in sys.stdin:
            line = line.strip()
            if not line:
                continue
            req = json.loads(line)
            resp = self.handle_request(req)
            if resp is not None:
                sys.stdout.write(json.dumps(resp) + "\n")
                sys.stdout.flush()
