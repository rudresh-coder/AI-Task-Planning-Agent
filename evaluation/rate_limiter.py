"""Persistent rolling-minute and rolling-24-hour API guard."""

from __future__ import annotations

import threading
import time
from datetime import datetime, timedelta, timezone

from .config import (
    EVAL_MAX_CONCURRENT_REQUESTS,
    EVAL_MIN_REQUEST_INTERVAL,
    EVAL_RPD_LIMIT,
    EVAL_RPM_LIMIT,
    EVAL_TPD_LIMIT,
    EVAL_TPM_LIMIT,
)
from .usage_tracker import UsageTracker


class QuotaBlock(RuntimeError):
    def __init__(self, reason: str, retry_after_seconds: float = 0.0):
        super().__init__(reason)
        self.reason = reason
        self.retry_after_seconds = retry_after_seconds


class RollingRateLimiter:
    def __init__(self, tracker: UsageTracker, now_fn=time.time, sleep_fn=time.sleep):
        self.tracker = tracker
        self.now_fn = now_fn
        self.sleep_fn = sleep_fn
        self._lock = threading.Lock()
        self._running = 0
        self._last_request_epoch = 0.0

    def status(self) -> dict:
        records = self.tracker.load()
        now = datetime.fromtimestamp(self.now_fn(), timezone.utc)
        minute = now - timedelta(minutes=1)
        day = now - timedelta(hours=24)

        minute_records = [r for r in records if self._in_window(r, minute)]
        day_records = [r for r in records if self._in_window(r, day)]
        minute_requests = len(minute_records)
        day_requests = len(day_records)
        minute_tokens = sum(int(r.get("total_tokens", 0) or 0) for r in minute_records)
        day_tokens = sum(int(r.get("total_tokens", 0) or 0) for r in day_records)
        elapsed = self.now_fn() - self._last_request_epoch if self._last_request_epoch else 10**9
        return {
            "minute_requests": minute_requests,
            "minute_tokens": minute_tokens,
            "day_requests": day_requests,
            "day_tokens": day_tokens,
            "remaining_requests_minute": max(0, EVAL_RPM_LIMIT - minute_requests),
            "remaining_requests_day": max(0, EVAL_RPD_LIMIT - day_requests),
            "remaining_tokens_minute": max(0, EVAL_TPM_LIMIT - minute_tokens),
            "remaining_tokens_day": max(0, EVAL_TPD_LIMIT - day_tokens),
            "seconds_until_interval": max(0.0, EVAL_MIN_REQUEST_INTERVAL - elapsed),
            "running_requests": self._running,
        }

    @staticmethod
    def _in_window(record: dict, cutoff: datetime) -> bool:
        stamp = record.get("timestamp_utc")
        if not stamp:
            return False
        try:
            parsed = datetime.fromisoformat(str(stamp).replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            return parsed >= cutoff
        except (TypeError, ValueError):
            return False

    def preflight(self, estimated_tokens: int, wait: bool = False) -> bool:
        with self._lock:
            if self._running >= EVAL_MAX_CONCURRENT_REQUESTS:
                raise QuotaBlock("maximum concurrent LLM requests reached")

            status = self.status()
            if status["remaining_requests_minute"] < 1:
                raise QuotaBlock("rolling one-minute request limit reached")
            if status["remaining_requests_day"] < 1:
                raise QuotaBlock("rolling 24-hour request limit reached")
            if status["remaining_tokens_minute"] < estimated_tokens:
                raise QuotaBlock("rolling one-minute token limit would be exceeded")
            if status["remaining_tokens_day"] < estimated_tokens:
                raise QuotaBlock("rolling 24-hour token limit would be exceeded")

            interval_wait = status["seconds_until_interval"]
            if interval_wait > 0:
                if not wait:
                    raise QuotaBlock("minimum request interval not elapsed", interval_wait)
                self.sleep_fn(interval_wait)

            self._running += 1
            self._last_request_epoch = self.now_fn()
            return True

    def finish_request(self) -> None:
        with self._lock:
            self._running = max(0, self._running - 1)

    def record_actual(self, record: dict) -> None:
        self.tracker.append(record)

    def reserve_workflow(self, estimated_requests: int, estimated_tokens: int) -> None:
        status = self.status()
        if estimated_requests > status["remaining_requests_day"]:
            raise QuotaBlock("not enough remaining daily request capacity for the workflow")
        if estimated_tokens > status["remaining_tokens_day"]:
            raise QuotaBlock("not enough remaining daily token capacity for the workflow")
        if estimated_requests > status["remaining_requests_minute"]:
            raise QuotaBlock("not enough remaining minute request capacity for the workflow")
        if estimated_tokens > status["remaining_tokens_minute"]:
            raise QuotaBlock("not enough remaining minute token capacity for the workflow")

    def stop_seconds(self) -> float:
        return max(0.0, self.status()["seconds_until_interval"])
