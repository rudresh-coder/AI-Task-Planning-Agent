"""Provider-aware token estimation with an explicit estimate/actual distinction."""

from __future__ import annotations

from typing import Iterable

import tiktoken

from .config import EVAL_SAFETY_MARGIN, MODEL


def count_text(text: str, model: str = MODEL) -> int:
    try:
        encoding = tiktoken.encoding_for_model(model.split("/", 1)[-1])
    except Exception:
        try:
            encoding = tiktoken.get_encoding("cl100k_base")
        except Exception:
            return max(1, len(text) // 4)
    return len(encoding.encode(text))


def estimate_request(messages: Iterable[dict], completion_reserve: int = 700, model: str = MODEL) -> dict:
    prompt_tokens = 4  # chat framing overhead
    for message in messages:
        prompt_tokens += 4
        prompt_tokens += count_text(str(message.get("role", "")), model)
        prompt_tokens += count_text(str(message.get("content", "")), model)
    prompt_tokens += 2
    completion_reserve = max(completion_reserve, 1)
    estimated_total = int((prompt_tokens + completion_reserve) * (1 + EVAL_SAFETY_MARGIN))
    return {
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_reserve,
        "total_tokens": estimated_total,
        "estimated": True,
        "source": "estimate",
    }


def extract_provider_usage(response_usage: object) -> dict:
    if response_usage is None:
        return {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0, "estimated": True, "source": "missing"}
    if isinstance(response_usage, dict):
        usage = response_usage
    else:
        usage = getattr(response_usage, "model_dump", lambda: {})()
        if not usage:
            usage = {
                "prompt_tokens": getattr(response_usage, "prompt_tokens", 0),
                "completion_tokens": getattr(response_usage, "completion_tokens", 0),
                "total_tokens": getattr(response_usage, "total_tokens", 0),
            }
    prompt = int(usage.get("prompt_tokens", 0) or 0)
    completion = int(usage.get("completion_tokens", 0) or 0)
    total = int(usage.get("total_tokens", prompt + completion) or (prompt + completion))
    return {"prompt_tokens": prompt, "completion_tokens": completion, "total_tokens": total, "estimated": False, "source": "provider"}
