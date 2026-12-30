import json

from contextledger.agents import PR141_INITIAL_CODE, PR142_MEKO_CODE
from contextledger.mcp_server import ContextLedgerMCPServer
from contextledger.tokenizer import sha256_canonical


def test_mcp_server_initialize_and_tools_list():
    srv = ContextLedgerMCPServer()
    init = srv.handle_request({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
    assert init["result"]["serverInfo"]["name"] == "contextledger-mcp"
    lst = srv.handle_request({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
    names = {t["name"] for t in lst["result"]["tools"]}
    assert {"audit_pr_code", "list_active_policies", "explain_pr_decision", "verify_audit_evidence"} == names


def test_mcp_server_audit_and_verify_evidence(tmp_path):
    srv = ContextLedgerMCPServer()
    r1 = srv.handle_request({
        "jsonrpc": "2.0",
        "id": 3,
        "method": "tools/call",
        "params": {"name": "audit_pr_code", "arguments": {"pr_id": "PR-141", "code": PR141_INITIAL_CODE}},
    })
    p1 = json.loads(r1["result"]["content"][0]["text"])
    assert p1["verdict"] == "BLOCKED"

    r2 = srv.handle_request({
        "jsonrpc": "2.0",
        "id": 4,
        "method": "tools/call",
        "params": {"name": "audit_pr_code", "arguments": {"pr_id": "PR-142", "code": PR142_MEKO_CODE}},
    })
    p2 = json.loads(r2["result"]["content"][0]["text"])
    assert p2["verdict"] == "APPROVED"

    ev_core = {"run_id": "test-run", "decision_timeline": [], "meko_environment": {"datapack_id": "dp-1"}}
    ev_file = tmp_path / "ev.json"
    ev_file.write_text(json.dumps({"evidence_sha256": sha256_canonical(ev_core), "evidence": ev_core}))
    r3 = srv.handle_request({
        "jsonrpc": "2.0",
        "id": 5,
        "method": "tools/call",
        "params": {"name": "verify_audit_evidence", "arguments": {"evidence_path": str(ev_file)}},
    })
    p3 = json.loads(r3["result"]["content"][0]["text"])
    assert p3["valid"] is True
