import json
import httpx
import pytest

from contextledger.meko_client import MekoConfig, MekoError, MekoMCPClient, extract_tool_result, parse_mcp_payload
from contextledger.tokenizer import TokenDelta, count_tokens, sha256_canonical


def test_tiktoken_counting_and_token_delta():
    t1 = count_tokens("INSERT INTO processed_webhooks (idempotency_key) VALUES ($1) ON CONFLICT DO NOTHING;")
    assert t1 > 10
    delta = TokenDelta.compute(baseline_tokens=4000, meko_tokens=400, output_tokens=200)
    assert delta.tokens_saved == 3600
    assert delta.reduction_pct == 90.0
    assert delta.efficiency_factor == 10.0
    assert delta.meko_cost_usd < delta.baseline_cost_usd


def test_sha256_canonical_deterministic_order():
    a = {"b": 2, "a": [1, 2, 3]}
    b = {"a": [1, 2, 3], "b": 2}
    assert sha256_canonical(a) == sha256_canonical(b)


def test_parse_sse_and_json_mcp_payloads():
    sse = 'event: message\ndata: {"jsonrpc":"2.0","id":1,"result":{"ok":true}}\n\n'
    assert parse_mcp_payload(sse)["result"]["ok"] is True
    assert parse_mcp_payload('{"jsonrpc":"2.0","id":2,"result":{"x":1}}')["result"]["x"] == 1


def test_extract_tool_result_unwraps_json_and_errors():
    ok = {"result": {"content": [{"type": "text", "text": '{"id":"abc-1"}'}], "isError": False}}
    assert extract_tool_result(ok) == {"id": "abc-1"}
    err = {"result": {"content": [{"type": "text", "text": '{"error":"bad_req"}'}], "isError": False}}
    with pytest.raises(MekoError):
        extract_tool_result(err)


def test_meko_client_mock_transport_roundtrip():
    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode())
        if body["method"] == "initialize":
            return httpx.Response(200, json={"jsonrpc": "2.0", "id": body["id"], "result": {"protocolVersion": "2025-03-26"}})
        if body["method"] == "tools/call":
            return httpx.Response(
                200,
                text='event: message\ndata: ' + json.dumps({
                    "jsonrpc": "2.0",
                    "id": body["id"],
                    "result": {"content": [{"type": "text", "text": json.dumps({"id": "conv-mock-1"})}], "isError": False},
                }) + "\n\n",
            )
        return httpx.Response(404)

    http = httpx.Client(transport=httpx.MockTransport(handler))
    client = MekoMCPClient(MekoConfig(mcp_url="https://mock.meko/mcp", api_key="test-key"), http_client=http)
    assert client.initialize()["protocolVersion"] == "2025-03-26"
    res = client.conversation_create(agent_id="a1", session_id="s1", title="T")
    assert res["id"] == "conv-mock-1"
    assert len(client.call_log) == 2
