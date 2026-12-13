import json

import pytest

from evaluation.config import EVAL_RPD_LIMIT, EVAL_RPM_LIMIT, EVAL_TPD_LIMIT, EVAL_TPM_LIMIT
from evaluation.rate_limiter import QuotaBlock, RollingRateLimiter
from evaluation.usage_tracker import LedgerRecoveryRequired, UsageTracker


def make_limiter(tmp_path, now=1000.0):
    ledger = UsageTracker(tmp_path / "usage.json")
    return RollingRateLimiter(ledger, now_fn=lambda: now, sleep_fn=lambda _: None)


def test_rolling_minute_request_limit(tmp_path):
    limiter = make_limiter(tmp_path)
    now = limiter.now_fn()
    for _ in range(EVAL_RPM_LIMIT):
        limiter.tracker.append({"timestamp_utc":"2099-01-01T00:00:00Z","model":"x","prompt_tokens":1,"completion_tokens":1,"total_tokens":2,"estimated":False,"request_type":"evaluation"})
    with pytest.raises(QuotaBlock):
        limiter.preflight(100)


def test_rolling_minute_token_limit(tmp_path):
    limiter = make_limiter(tmp_path)
    for _ in range(2):
        limiter.tracker.append({"timestamp_utc":"2099-01-01T00:00:00Z","model":"x","prompt_tokens":3000,"completion_tokens":0,"total_tokens":3000,"estimated":False,"request_type":"evaluation"})
    with pytest.raises(QuotaBlock):
        limiter.preflight(100)


def test_preflight_wait_interval(tmp_path):
    limiter = make_limiter(tmp_path)
    assert limiter.preflight(100, wait=True)
    assert limiter.status()["running_requests"] == 1
    limiter.finish_request()


def test_ledger_corruption(tmp_path):
    ledger = UsageTracker(tmp_path / "ledger.json")
    ledger.ledger_path.write_text("{bad", encoding="utf-8")
    with pytest.raises(LedgerRecoveryRequired):
        ledger.load()


def test_record_actual_usage(tmp_path):
    limiter = make_limiter(tmp_path)
    limiter.record_actual({"model":"groq/openai/gpt-oss-120b","prompt_tokens":10,"completion_tokens":5,"total_tokens":15,"estimated":False,"request_type":"evaluation"})
    assert limiter.status()["day_tokens"] == 15


def test_provider_limits_are_not_exceeded():
    assert EVAL_RPM_LIMIT <= 30
    assert EVAL_RPD_LIMIT <= 1000
    assert EVAL_TPM_LIMIT <= 8000
    assert EVAL_TPD_LIMIT <= 200000
