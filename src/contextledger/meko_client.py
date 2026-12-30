"""Streamable-HTTP JSON-RPC 2.0 MCP client for Meko Cloud and local open-source Meko."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx


class MekoError(RuntimeError):
    """Raised when a Meko MCP call fails or returns a protocol error."""


def parse_mcp_payload(raw_text: str) -> dict[str, Any]:
    """Parse either Streamable-HTTP SSE (`data: {...}`) or plain JSON-RPC body."""
    text = (raw_text or "").strip()
    if not text:
        raise MekoError("Empty response from Meko MCP endpoint")
    if text.startswith("{"):
        return json.loads(text)
    data_lines = [line[5:].strip() for line in text.splitlines() if line.startswith("data:")]
    for candidate in reversed(data_lines):
        if candidate and candidate.startswith("{"):
            return json.loads(candidate)
    raise MekoError(f"Unparseable MCP response: {text[:240]}")


def extract_tool_result(rpc_response: dict[str, Any]) -> Any:
    """Unwrap MCP tools/call response content into JSON or string."""
    if "error" in rpc_response and rpc_response["error"]:
        raise MekoError(f"MCP RPC error: {rpc_response['error']}")
    result = rpc_response.get("result") or {}
    content = result.get("content") or []
    texts = [item.get("text", "") for item in content if isinstance(item, dict) and item.get("type") == "text"]
    joined = "\n".join(texts).strip()
    if result.get("isError"):
        raise MekoError(f"MCP tool returned error: {joined or result}")
    if not joined:
        return result
    try:
        parsed = json.loads(joined)
        if isinstance(parsed, dict) and parsed.get("error") and len(parsed) <= 3:
            raise MekoError(f"Meko tool error: {parsed}")
        return parsed
    except json.JSONDecodeError:
        return joined


@dataclass
class MekoConfig:
    mcp_url: str
    api_key: str | None = None
    timeout_seconds: float = 30.0

    @classmethod
    def from_env(cls, env_file: str | Path | None = None) -> "MekoConfig":
        loaded: dict[str, str] = {}
        candidates = []
        if env_file:
            candidates.append(Path(env_file).expanduser())
        else:
            candidates.append(Path("~/.config/meko-cloud.env").expanduser())
        for path in candidates:
            if path.is_file():
                for line in path.read_text(encoding="utf-8").splitlines():
                    line = line.strip()
                    if line and not line.startswith("#") and "=" in line:
                        k, v = line.split("=", 1)
                        loaded[k.strip()] = v.strip()
                break
        mcp_url = os.environ.get("MEKO_CLOUD_URL") or loaded.get("MEKO_CLOUD_URL") or "http://127.0.0.1:7777/mcp"
        api_key = os.environ.get("MEKO_CLOUD_API_KEY") or loaded.get("MEKO_CLOUD_API_KEY") or None
        return cls(mcp_url=mcp_url, api_key=api_key)


class MekoMCPClient:
    """Production client covering all 7 Meko pillars over standard MCP JSON-RPC."""

    def __init__(self, config: MekoConfig, http_client: httpx.Client | None = None) -> None:
        self.config = config
        self._owns_client = http_client is None
        self._http = http_client or httpx.Client(timeout=config.timeout_seconds)
        self._session_id: str | None = None
        self._req_id = 0
        self.call_log: list[dict[str, Any]] = []

    def close(self) -> None:
        if self._owns_client:
            self._http.close()

    def __enter__(self) -> "MekoMCPClient":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()

    def _headers(self) -> dict[str, str]:
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        }
        if self.config.api_key:
            headers["Authorization"] = f"Bearer {self.config.api_key}"
        if self._session_id:
            headers["Mcp-Session-Id"] = self._session_id
        return headers

    def rpc(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        self._req_id += 1
        body = {"jsonrpc": "2.0", "id": self._req_id, "method": method, "params": params}
        t0 = time.perf_counter()
        resp = self._http.post(self.config.mcp_url, headers=self._headers(), json=body)
        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        if resp.status_code >= 400:
            raise MekoError(f"HTTP {resp.status_code} from {self.config.mcp_url}: {resp.text[:300]}")
        sid = resp.headers.get("Mcp-Session-Id")
        if sid:
            self._session_id = sid
        parsed = parse_mcp_payload(resp.text)
        self.call_log.append(
            {
                "method": method,
                "tool": params.get("name") if method == "tools/call" else None,
                "latency_ms": elapsed_ms,
                "status": resp.status_code,
            }
        )
        return parsed

    def initialize(self, client_name: str = "contextledger", version: str = "0.1.0") -> dict[str, Any]:
        res = self.rpc(
            "initialize",
            {
                "protocolVersion": "2025-03-26",
                "capabilities": {},
                "clientInfo": {"name": client_name, "version": version},
            },
        )
        return res.get("result") or {}

    def list_tools(self) -> list[dict[str, Any]]:
        res = self.rpc("tools/list", {})
        return (res.get("result") or {}).get("tools") or []

    def call_tool(self, name: str, arguments: dict[str, Any]) -> Any:
        cleaned = {k: v for k, v in arguments.items() if v is not None}
        res = self.rpc("tools/call", {"name": name, "arguments": cleaned})
        return extract_tool_result(res)

    # --- Projects & Datapacks ---

    def datapack_list(self, conversation_id: str, query: str | None = None) -> list[dict[str, Any]]:
        res = self.call_tool("datapack_list", {"conversation_id": conversation_id, "query": query})
        if isinstance(res, list):
            return res
        if isinstance(res, dict) and isinstance(res.get("datapacks"), list):
            return res["datapacks"]
        return []

    def datapack_create(
        self,
        name: str,
        description: str,
        conversation_id: str,
        folder_id: str | None = None,
    ) -> dict[str, Any]:
        return self.call_tool(
            "datapack_create",
            {
                "name": name,
                "description": description,
                "conversation_id": conversation_id,
                "folder_id": folder_id,
            },
        )

    def datapack_describe(self, datapack_id: str, conversation_id: str, include_status: bool = True) -> dict[str, Any]:
        return self.call_tool(
            "datapack_describe",
            {
                "datapack_id": datapack_id,
                "conversation_id": conversation_id,
                "include_status": include_status,
            },
        )

    # --- Conversations & Decision Traces ---

    def conversation_create(
        self,
        agent_id: str,
        session_id: str,
        title: str,
        datapack_id: str | None = None,
        run_id: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        return self.call_tool(
            "conversation_create",
            {
                "agent_id": agent_id,
                "session_id": session_id,
                "title": title,
                "datapack_id": datapack_id,
                "run_id": run_id,
                "metadata": json.dumps(metadata) if metadata else None,
            },
        )

    def conversation_add_message(
        self,
        conversation_id: str,
        input_text: str,
        output_text: str,
        agent_id: str,
        datapack_id: str,
        reasoning: str | None = None,
        plan: list[str] | None = None,
        metadata: dict[str, Any] | None = None,
        seed: str | None = None,
    ) -> dict[str, Any]:
        return self.call_tool(
            "conversation_add_message",
            {
                "conversation_id": conversation_id,
                "input": input_text,
                "output": output_text,
                "agent_id": agent_id,
                "datapack_id": datapack_id,
                "reasoning": reasoning,
                "plan": plan,
                "metadata": json.dumps(metadata) if metadata else None,
                "seed": seed,
            },
        )

    def conversation_get(
        self,
        conversation_id: str,
        agent_id: str,
        datapack_id: str,
        include_messages: bool = True,
    ) -> dict[str, Any]:
        return self.call_tool(
            "conversation_get",
            {
                "conversation_id": conversation_id,
                "agent_id": agent_id,
                "datapack_id": datapack_id,
                "include_messages": include_messages,
            },
        )

    # --- Knowledge Base (including S3 presigned POST upload + index polling) ---

    def upload_knowledge_file(
        self,
        file_path: str | Path,
        conversation_id: str,
        datapack_id: str,
        agent_id: str,
        wait_indexed: bool = True,
        max_wait_seconds: int = 60,
    ) -> dict[str, Any]:
        path = Path(file_path)
        raw_bytes = path.read_bytes()
        content_hash = hashlib.sha256(raw_bytes).hexdigest()
        head_b64 = base64.b64encode(raw_bytes[:3072]).decode("ascii")

        ticket = self.call_tool(
            "knowledgebase_upload_document",
            {
                "filename": path.name,
                "size": len(raw_bytes),
                "content_hash": content_hash,
                "content_head_base64": head_b64,
                "conversation_id": conversation_id,
                "datapack_id": datapack_id,
                "agent_id": agent_id,
            },
        )

        # Complete presigned S3 upload when ticket contains url + fields
        upload_status = "already_present_or_direct"
        doc_key = None
        if isinstance(ticket, dict):
            fields = ticket.get("fields") or {}
            doc_key = ticket.get("key") or fields.get("key") or ticket.get("document_key")
            upload_url = ticket.get("url")
            if upload_url and fields:
                s3_resp = self._http.post(
                    upload_url,
                    data=fields,
                    files={"file": (path.name, raw_bytes, "text/markdown")},
                )
                if s3_resp.status_code not in (200, 201, 204):
                    raise MekoError(f"S3 presigned upload failed ({s3_resp.status_code}): {s3_resp.text[:240]}")
                upload_status = f"s3_uploaded_{s3_resp.status_code}"

        final_status: Any = None
        if wait_indexed and doc_key:
            deadline = time.time() + max_wait_seconds
            while time.time() < deadline:
                final_status = self.call_tool(
                    "knowledgebase_document_status",
                    {
                        "document_key": doc_key,
                        "conversation_id": conversation_id,
                        "datapack_id": datapack_id,
                        "agent_id": agent_id,
                    },
                )
                st_str = json.dumps(final_status).lower()
                if any(done in st_str for done in ("completed", "indexed", "ready", "success", "processed")):
                    break
                if any(bad in st_str for bad in ("failed", "error")):
                    break
                time.sleep(2.0)

        return {
            "filename": path.name,
            "size_bytes": len(raw_bytes),
            "sha256": content_hash,
            "document_key": doc_key,
            "upload_status": upload_status,
            "index_status": final_status,
        }

    # --- Memory, Collective Promotion & Context Search ---

    def memory_add(
        self,
        text: str,
        conversation_id: str,
        agent_id: str,
        datapack_id: str,
        metadata: dict[str, Any] | None = None,
    ) -> Any:
        return self.call_tool(
            "memory_add",
            {
                "text": text,
                "conversation_id": conversation_id,
                "agent_id": agent_id,
                "datapack_id": datapack_id,
                "metadata": json.dumps(metadata) if metadata else None,
            },
        )

    def memory_get_all(self, conversation_id: str, agent_id: str, datapack_id: str) -> Any:
        return self.call_tool(
            "memory_get_all",
            {"conversation_id": conversation_id, "agent_id": agent_id, "datapack_id": datapack_id},
        )

    def memory_promote(
        self,
        memory_ids: list[str],
        conversation_id: str,
        agent_id: str,
        datapack_id: str,
    ) -> Any:
        return self.call_tool(
            "memory_promote",
            {
                "memory_ids": memory_ids,
                "conversation_id": conversation_id,
                "agent_id": agent_id,
                "datapack_id": datapack_id,
            },
        )

    def context_search(
        self,
        query: str,
        conversation_id: str,
        agent_id: str,
        datapack_id: str,
        limit: int = 5,
        force_source: str = "auto",
        prompt: str | None = None,
        verify: bool = False,
    ) -> Any:
        return self.call_tool(
            "context_search",
            {
                "query": query,
                "conversation_id": conversation_id,
                "agent_id": agent_id,
                "datapack_id": datapack_id,
                "limit": limit,
                "force_source": force_source,
                "prompt": prompt,
                "verify": verify,
            },
        )


    def knowledgebase_search(
        self,
        query: str,
        conversation_id: str,
        datapack_id: str,
        agent_id: str | None = None,
        limit: int = 5,
    ) -> Any:
        return self.call_tool(
            "knowledgebase_search",
            {
                "query": query,
                "conversation_id": conversation_id,
                "datapack_id": datapack_id,
                "agent_id": agent_id,
                "limit": limit,
            },
        )

    # --- Artifacts & Token Usage ---

    def artifact_put(
        self,
        filename: str,
        content_bytes: bytes,
        content_type: str,
        conversation_id: str,
        datapack_id: str,
        agent_id: str,
    ) -> Any:
        return self.call_tool(
            "artifact_put",
            {
                "filename": filename,
                "content_base64": base64.b64encode(content_bytes).decode("ascii"),
                "content_type": content_type,
                "conversation_id": conversation_id,
                "datapack_id": datapack_id,
                "agent_id": agent_id,
            },
        )

    def artifact_get(
        self,
        content_hash: str,
        conversation_id: str,
        datapack_id: str,
        agent_id: str,
    ) -> Any:
        return self.call_tool(
            "artifact_get",
            {
                "content_hash": content_hash,
                "conversation_id": conversation_id,
                "datapack_id": datapack_id,
                "agent_id": agent_id,
            },
        )

    def track_token_usage(
        self,
        conversation_id: str,
        name: str,
        input_tokens: int,
        output_tokens: int,
        model: str,
        datapack_id: str,
        message_id: str | None = None,
    ) -> Any:
        return self.call_tool(
            "track_token_usage",
            {
                "conversation_id": conversation_id,
                "name": name,
                "input_tokens": input_tokens,
                "output_tokens": output_tokens,
                "total_tokens": input_tokens + output_tokens,
                "model": model,
                "message_id": message_id,
                "datapack_id": datapack_id,
            },
        )

    # --- Self-Learning Loop ---

    def selflearning_status(self, conversation_id: str, datapack_id: str, last: str = "7d") -> Any:
        return self.call_tool(
            "selflearning_status",
            {"conversation_id": conversation_id, "datapack_id": datapack_id, "last": last},
        )

    def selflearning_query_log(
        self,
        conversation_id: str,
        datapack_id: str,
        band: str = "all",
        last: str = "7d",
        page: int = 1,
    ) -> Any:
        return self.call_tool(
            "selflearning_query_log",
            {
                "conversation_id": conversation_id,
                "datapack_id": datapack_id,
                "band": band,
                "last": last,
                "page": page,
            },
        )

    def selflearning_verify(
        self,
        conversation_id: str,
        datapack_id: str,
        log_id: str | None = None,
        test_prompt_id: str | None = None,
    ) -> Any:
        return self.call_tool(
            "selflearning_verify",
            {
                "conversation_id": conversation_id,
                "datapack_id": datapack_id,
                "log_id": log_id,
                "test_prompt_id": test_prompt_id,
            },
        )
