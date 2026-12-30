"""CLI entry point for ContextLedger."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .agents import run_live_adlc_workflow
from .mcp_server import ContextLedgerMCPServer
from .meko_client import MekoConfig, MekoMCPClient
from .policy_store import PolicyLedgerStore
from .tokenizer import sha256_canonical


def cmd_run_live(args: argparse.Namespace) -> int:
    cfg = MekoConfig.from_env(args.env_file)
    if args.mcp_url:
        cfg.mcp_url = args.mcp_url
    corpus_dir = Path(args.corpus_dir).resolve()
    out_path = Path(args.output).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    db_path = Path(args.sqlite_db).resolve() if args.sqlite_db else ":memory:"

    store = PolicyLedgerStore(database_url=args.database_url, sqlite_path=db_path)
    try:
        with MekoMCPClient(cfg) as client:
            bundle = run_live_adlc_workflow(
                client=client,
                store=store,
                corpus_dir=corpus_dir,
                datapack_name=args.datapack_name,
            )
    finally:
        store.close()

    out_path.write_text(json.dumps(bundle, indent=2, ensure_ascii=False), encoding="utf-8")
    ev = bundle["evidence"]
    tot = ev["token_benchmark"]["totals"]
    promo = ev["shared_memory_promotion"]
    sl = ev["self_learning_loop"]
    print(f"ContextLedger live run completed: {ev['run_id']}")
    print(f"  Meko Endpoint : {ev['meko_environment']['endpoint']}")
    print(f"  Datapack ID   : {ev['meko_environment']['datapack_id']} ({ev['meko_environment']['datapack_name']})")
    print(f"  MCP Calls     : {ev['meko_environment']['mcp_calls_executed']} live calls across {len(ev['meko_environment']['meko_primitives_used'])} primitives")
    print(f"  Memory Promote: {promo['rule_id']} -> {promo['promoted_memory_id']} (fresh-session recall={promo['recalled_in_fresh_session']})")
    print(f"  PR-142 Score  : Baseline {promo['pr142_baseline_score']} vs Meko {promo['pr142_meko_score']}")
    print(f"  Self-Learning : {sl['before_match_quality']} (grounded={sl['before_grounded']}) -> {sl['after_match_quality']} (grounded={sl['after_grounded']})")
    print(f"  Token Savings : {tot['baseline_input_tokens']} -> {tot['meko_input_tokens']} input tokens (-{tot['reduction_pct']}%, {tot['efficiency_factor']}x efficiency)")
    print(f"  Evidence SHA  : {bundle['evidence_sha256']}")
    print(f"  Saved To      : {out_path}")
    return 0


def cmd_verify_evidence(args: argparse.Namespace) -> int:
    path = Path(args.evidence)
    raw = json.loads(path.read_text(encoding="utf-8"))
    expected = raw.get("evidence_sha256", "")
    computed = sha256_canonical(raw["evidence"])
    ok = expected == computed
    print(f"SHA-256 Expected : {expected}")
    print(f"SHA-256 Computed : {computed}")
    print(f"Integrity Valid  : {ok}")
    return 0 if ok else 1


def cmd_inspect_trace(args: argparse.Namespace) -> int:
    raw = json.loads(Path(args.evidence).read_text(encoding="utf-8"))
    ev = raw["evidence"]
    print(f"=== ContextLedger 2-Minute Decision Trace ({args.pr}) ===")
    print(f"Datapack: {ev['meko_environment']['datapack_id']} | Evidence SHA-256: {raw['evidence_sha256'][:16]}...")
    for s in ev["decision_timeline"]:
        if args.pr != "ALL" and s["pr_id"] != args.pr:
            continue
        print(f"\n[Step {s['step_order']}] {s['agent_id']} ({s['tool_role']}) -> {s['verdict']}")
        print(f"  Action   : {s['action']}")
        print(f"  Reasoning: {s['reasoning']}")
        print(f"  Meko Conv: {s['meko_conversation_id']} | Msg: {s['meko_message_id']}")
        print(f"  Tokens   : Meko {s['prompt_tokens_meko']} vs Baseline {s['prompt_tokens_baseline']} (-{s['reduction_pct']}%)")
    return 0


def cmd_mcp(_args: argparse.Namespace) -> int:
    ContextLedgerMCPServer().serve_stdio()
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="contextledger", description="ContextLedger — Governed multi-agent ADLC memory & trace engine on Meko")
    sub = parser.add_subparsers(dest="command", required=True)

    p_run = sub.add_parser("run-live", help="Run full 6-stage live ADLC workflow & benchmark against Meko Cloud or local Meko")
    p_run.add_argument("--env-file", default=None, help="Path to meko-cloud.env (default: ~/.config/meko-cloud.env)")
    p_run.add_argument("--mcp-url", default=None, help="Override MCP endpoint URL (e.g. http://127.0.0.1:7777/mcp)")
    p_run.add_argument("--corpus-dir", default="corpus", help="Directory of engineering ADR markdown files")
    p_run.add_argument("--output", default="docs/data/live_evidence.json", help="Output evidence JSON path")
    p_run.add_argument("--datapack-name", default=None, help="Custom Meko datapack name")
    p_run.add_argument("--database-url", default=None, help="Optional PostgreSQL/YugabyteDB DATABASE_URL")
    p_run.add_argument("--sqlite-db", default=None, help="Optional SQLite DB file path")
    p_run.set_defaults(func=cmd_run_live)

    p_ver = sub.add_parser("verify-evidence", help="Verify canonical SHA-256 integrity of a live_evidence.json bundle")
    p_ver.add_argument("evidence", help="Path to live_evidence.json")
    p_ver.set_defaults(func=cmd_verify_evidence)

    p_ins = sub.add_parser("inspect-trace", help="Print a 2-minute human-readable decision trace for a PR")
    p_ins.add_argument("evidence", help="Path to live_evidence.json")
    p_ins.add_argument("--pr", default="ALL", help="PR ID filter (PR-141, PR-142, or ALL)")
    p_ins.set_defaults(func=cmd_inspect_trace)

    p_mcp = sub.add_parser("mcp", help="Run ContextLedger stdio JSON-RPC 2.0 MCP server")
    p_mcp.set_defaults(func=cmd_mcp)

    parsed = parser.parse_args(argv)
    return parsed.func(parsed)


if __name__ == "__main__":
    sys.exit(main())
