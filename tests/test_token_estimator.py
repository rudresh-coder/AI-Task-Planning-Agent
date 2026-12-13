from evaluation.token_estimator import count_text, estimate_request, extract_provider_usage


def test_estimation_has_safety_margin():
    estimate = estimate_request([{"role":"system","content":"Plan clearly"}], completion_reserve=500)
    assert estimate["estimated"] is True
    assert estimate["prompt_tokens"] > 0
    assert estimate["total_tokens"] >= 500


def test_token_fallback():
    assert count_text("hello world", "unknown/model/name") >= 1


def test_provider_usage_authoritative():
    usage = extract_provider_usage({"prompt_tokens":12,"completion_tokens":8,"total_tokens":20})
    assert usage["estimated"] is False
    assert usage["source"] == "provider"
    assert usage["total_tokens"] == 20


def test_missing_usage_is_marked_estimated():
    usage = extract_provider_usage(None)
    assert usage["estimated"] is True
    assert usage["source"] == "missing"
