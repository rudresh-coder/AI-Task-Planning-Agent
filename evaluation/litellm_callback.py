"""LiteLLM pre/post-call accounting hooks for real CrewAI underlying requests."""

from __future__ import annotations

import time
from typing import Any

from .config import MODEL
from .rate_limiter import RollingRateLimiter
from .token_estimator import estimate_request, extract_provider_usage


class EvaluationLiteLLMCallback:
    """Records actual usage and performs a pre-call quota guard where LiteLLM supports callbacks."""

    def __init__(self, limiter: RollingRateLimiter):
        self.limiter = limiter
        self.request_count = 0
        self.prompt_tokens = 0
        self.completion_tokens = 0
        self.total_tokens = 0
        self.usage_source = "missing"
        self.errors: list[str] = []

    def reset_workflow(self) -> None:
        self.request_count = 0
        self.prompt_tokens = 0
        self.completion_tokens = 0
        self.total_tokens = 0
        self.usage_source = "estimated"
        self.errors = []

    def log_pre_api_call(self, model: str, messages: list[dict], kwargs: dict) -> None:
        estimate = estimate_request(messages)
        self.limiter.preflight(estimate["total_tokens"])

    async def async_log_pre_api_call(self, model: str, messages: list[dict], kwargs: dict) -> None:
        self.log_pre_api_call(model, messages, kwargs)

    def log_success_event(self, kwargs: dict, response_obj: Any, start_time: float, end_time: float) -> None:
        self.request_count += 1
        usage = extract_provider_usage(kwargs.get("litellm_params", {}).get("metadata", {}).get("usage") if isinstance(kwargs, dict) else None)
        if usage["source"] == "missing":
            usage = extract_provider_usage(getattr(response_obj, "usage", None))
        if usage["source"] == "missing":
            usage = extract_provider_usage(kwargs.get("response_cost", None) if isinstance(kwargs, dict) else None)
        if usage["source"] == "provider":
            self.usage_source = "provider"
        self.prompt_tokens += usage["prompt_tokens"]
        self.completion_tokens += usage["completion_tokens"]
        self.total_tokens += usage["total_tokens"]
        self.limiter.record_actual({
            "model": MODEL,
            "prompt_tokens": usage["prompt_tokens"],
            "completion_tokens": usage["completion_tokens"],
            "total_tokens": usage["total_tokens"],
            "estimated": usage["estimated"],
            "request_type": "evaluation",
            "event": "success",
        })
        self.limiter.finish_request()

    async def async_log_success_event(self, kwargs: dict, response_obj: Any, start_time: float, end_time: float) -> None:
        self.log_success_event(kwargs, response_obj, start_time, end_time)

    def log_failure_event(self, kwargs: dict, response_obj: Any, start_time: float, end_time: float) -> None:
        self.request_count += 1
        error_text = str(kwargs.get("exception", response_obj or "unknown_api_error"))
        if "429" in error_text or "rate" in error_text.lower():
            kind = "rate_limit"
        elif "auth" in error_text.lower() or "401" in error_text or "403" in error_text:
            kind = "authentication_error"
        elif "timeout" in error_text.lower():
            kind = "timeout"
        elif "network" in error_text.lower() or "connection" in error_text.lower():
            kind = "network_error"
        elif "model" in error_text.lower():
            kind = "invalid_model"
        else:
            kind = "api_error"
        self.errors.append(kind)
        self.limiter.record_actual({
            "model": MODEL,
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "total_tokens": 0,
            "estimated": True,
            "request_type": "evaluation",
            "event": "failure",
            "error_type": kind,
        })
        self.limiter.finish_request()

    async def async_log_failure_event(self, kwargs: dict, response_obj: Any, start_time: float, end_time: float) -> None:
        self.log_failure_event(kwargs, response_obj, start_time, end_time)
