"""Exact token accounting (tiktoken o200k_base) and cryptographic evidence hashing."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any

import tiktoken

# Standard frontier model reference pricing (USD per 1M tokens)
DEFAULT_INPUT_USD_PER_1M = 2.50
DEFAULT_OUTPUT_USD_PER_1M = 10.00

_ENCODER = None


def get_encoder() -> tiktoken.Encoding:
    global _ENCODER
    if _ENCODER is None:
        try:
            _ENCODER = tiktoken.get_encoding("o200k_base")
        except Exception:
            _ENCODER = tiktoken.get_encoding("cl100k_base")
    return _ENCODER


def count_tokens(text: str) -> int:
    if not text:
        return 0
    return len(get_encoder().encode(text))


def estimate_cost_usd(
    input_tokens: int,
    output_tokens: int = 0,
    input_rate: float = DEFAULT_INPUT_USD_PER_1M,
    output_rate: float = DEFAULT_OUTPUT_USD_PER_1M,
) -> float:
    cost = (input_tokens / 1_000_000.0) * input_rate + (output_tokens / 1_000_000.0) * output_rate
    return round(cost, 6)


def canonical_json_bytes(payload: Any) -> bytes:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def sha256_canonical(payload: Any) -> str:
    return hashlib.sha256(canonical_json_bytes(payload)).hexdigest()


@dataclass(frozen=True)
class TokenDelta:
    baseline_tokens: int
    meko_tokens: int
    tokens_saved: int
    reduction_pct: float
    efficiency_factor: float
    baseline_cost_usd: float
    meko_cost_usd: float

    @classmethod
    def compute(cls, baseline_tokens: int, meko_tokens: int, output_tokens: int = 0) -> "TokenDelta":
        saved = max(0, baseline_tokens - meko_tokens)
        pct = round((saved / baseline_tokens) * 100.0, 2) if baseline_tokens > 0 else 0.0
        factor = round(baseline_tokens / meko_tokens, 2) if meko_tokens > 0 else 0.0
        return cls(
            baseline_tokens=baseline_tokens,
            meko_tokens=meko_tokens,
            tokens_saved=saved,
            reduction_pct=pct,
            efficiency_factor=factor,
            baseline_cost_usd=estimate_cost_usd(baseline_tokens, output_tokens),
            meko_cost_usd=estimate_cost_usd(meko_tokens, output_tokens),
        )
