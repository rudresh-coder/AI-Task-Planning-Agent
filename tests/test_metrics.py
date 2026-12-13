import pytest

from evaluation.metrics import aggregate_results, latency_summary, percentile


def test_percentile_and_latency():
    assert percentile([1.0, 2.0, 3.0], 0.5) == 2.0
    summary = latency_summary([1.0, 2.0, 3.0])
    assert summary["count"] == 3
    assert summary["p50"] == 2.0


def test_metrics_hide_missing():
    metrics = aggregate_results([])
    assert metrics["attempted_workflows"] == 0
    assert metrics["json_validity_percent"] == 0


def test_metrics_success_and_failures():
    rows = [
        {"status":"success","structured_response_received":True,"json_valid":True,"schema_compliant":True,"workflow_latency_seconds":1,"api_request_count":4,"prompt_tokens":100,"completion_tokens":200,"total_tokens":300,"error_type":"none","category":"Study"},
        {"status":"failed","structured_response_received":False,"json_valid":False,"schema_compliant":False,"workflow_latency_seconds":0.5,"api_request_count":1,"prompt_tokens":0,"completion_tokens":0,"total_tokens":0,"error_type":"timeout","category":"Study"},
    ]
    metrics = aggregate_results(rows)
    assert metrics["successful_workflows"] == 1
    assert metrics["failed_workflows"] == 1
    assert metrics["failure_rate_percent"] == 50
    assert metrics["api_requests"] == 5
