from contextledger.agents import PR141_INITIAL_CODE, PR141_PATCHED_CODE, PR142_BASELINE_CODE, PR142_MEKO_CODE
from contextledger.policy_store import DEFAULT_RULES, PolicyLedgerStore, evaluate_code_against_policies


def test_pr141_initial_catches_missing_replay_window():
    ev = evaluate_code_against_policies(PR141_INITIAL_CODE, DEFAULT_RULES)
    assert not ev.passed
    assert ev.rules_checked == 5
    assert ev.rules_passed == 4
    assert [v["rule_id"] for v in ev.violations] == ["SEC-REPLAY-04"]


def test_pr141_patched_and_pr142_meko_pass_all_five_gates():
    ev141 = evaluate_code_against_policies(PR141_PATCHED_CODE, DEFAULT_RULES)
    ev142 = evaluate_code_against_policies(PR142_MEKO_CODE, DEFAULT_RULES)
    assert ev141.passed and ev141.rules_passed == 5
    assert ev142.passed and ev142.rules_passed == 5


def test_pr142_baseline_repeats_missing_replay_bug():
    ev = evaluate_code_against_policies(PR142_BASELINE_CODE, DEFAULT_RULES)
    assert not ev.passed
    assert [v["rule_id"] for v in ev.violations] == ["SEC-REPLAY-04"]


def test_bad_code_fails_multiple_critical_rules():
    bad = '''
def bad_webhook(body, headers, payload, db):
    if headers["sig"] == "abc":
        val = float(payload["amount"])
        db.execute("SELECT id FROM processed_webhooks WHERE idempotency_key=%s")
        return {"ok": True}
'''
    ev = evaluate_code_against_policies(bad, DEFAULT_RULES)
    violated = {v["rule_id"] for v in ev.violations}
    assert {"SEC-HMAC-01", "DATA-IDEMP-02", "DB-LEDGER-02", "API-ERR-01", "SEC-REPLAY-04"}.issubset(violated)


def test_relational_policy_ledger_roundtrip():
    store = PolicyLedgerStore()
    store.seed_default_rules()
    ev = evaluate_code_against_policies(PR141_PATCHED_CODE, DEFAULT_RULES)
    store.upsert_pr_review(
        pr_id="PR-141",
        title="Settlement Webhook",
        author_agent="cursor-builder",
        reviewer_agent="release-gatekeeper",
        session_mode="meko_shared",
        status="APPROVED",
        evaluation=ev,
        meko_conv_id="conv-123",
        artifact_sha256="deadbeef",
    )
    store.insert_decision_trace(
        trace_id="tr-1",
        pr_id="PR-141",
        step_order=1,
        agent_id="codex-auditor",
        tool_role="Codex",
        action="audit",
        verdict="APPROVED",
        reasoning="All checks green.",
        plan=["Check HMAC", "Check ON CONFLICT"],
        meko_conv_id="conv-123",
        meko_message_id="msg-1",
        meko_citations=[],
        prompt_tokens=200,
        completion_tokens=80,
        latency_ms=120,
    )
    snap = store.export_snapshot()
    assert snap["backend"] == "sqlite"
    assert len(snap["policy_rules"]) == 5
    assert snap["pr_reviews"][0]["status"] == "APPROVED"
    assert snap["decision_traces"][0]["meko_message_id"] == "msg-1"
    store.close()
