"""Metric and report calculations for evaluation runs."""

from __future__ import annotations

import json
import statistics
from collections import Counter, defaultdict
from pathlib import Path


def percentile(values: list[float], percentile_value: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    position = (len(ordered) - 1) * percentile_value
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    fraction = position - lower
    return ordered[lower] * (1 - fraction) + ordered[upper] * fraction


def aggregate_results(results: list[dict]) -> dict:
    attempted = len(results)
    successful = sum(r.get("status") == "success" for r in results)
    failed = sum(r.get("status") != "success" for r in results)
    structured = sum(bool(r.get("structured_response_received")) for r in results)
    parsed = sum(bool(r.get("json_valid")) for r in results)
    schema_parsed = sum(bool(r.get("schema_compliant")) for r in results)
    success_latencies = [float(r["workflow_latency_seconds"]) for r in results if r.get("status") == "success" and r.get("workflow_latency_seconds") is not None]
    failed_latencies = [float(r["workflow_latency_seconds"]) for r in results if r.get("status") != "success" and r.get("workflow_latency_seconds") is not None]

    category: dict[str, dict] = {}
    grouped: dict[str, list[dict]] = defaultdict(list)
    for row in results:
        grouped[str(row.get("category", "Unknown"))].append(row)
    for name, rows in grouped.items():
        category[name] = {
            "attempted": len(rows),
            "success_rate": 100 * sum(r.get("status") == "success" for r in rows) / len(rows),
            "schema_compliance": 100 * sum(r.get("schema_compliant") is True for r in rows) / len(rows),
            "mean_latency_seconds": statistics.fmean([float(r["workflow_latency_seconds"]) for r in rows if r.get("workflow_latency_seconds") is not None]) if any(r.get("workflow_latency_seconds") is not None for r in rows) else None,
        }

    return {
        "attempted_workflows": attempted,
        "successful_workflows": successful,
        "failed_workflows": failed,
        "failure_rate_percent": 100 * failed / attempted if attempted else 0,
        "structured_responses_received": structured,
        "parsed_json_responses": parsed,
        "json_validity_percent": 100 * parsed / structured if structured else 0,
        "schema_compliant_parsed_responses": schema_parsed,
        "schema_compliance_percent_of_parsed": 100 * schema_parsed / parsed if parsed else 0,
        "schema_compliance_percent_of_attempted": 100 * schema_parsed / attempted if attempted else 0,
        "latency": {
            "success": latency_summary(success_latencies),
            "failed": latency_summary(failed_latencies),
            "all": latency_summary([*success_latencies, *failed_latencies]),
        },
        "api_requests": sum(int(r.get("api_request_count", 0) or 0) for r in results),
        "prompt_tokens": sum(int(r.get("prompt_tokens", 0) or 0) for r in results),
        "completion_tokens": sum(int(r.get("completion_tokens", 0) or 0) for r in results),
        "total_tokens": sum(int(r.get("total_tokens", 0) or 0) for r in results),
        "average_requests_per_workflow": sum(int(r.get("api_request_count", 0) or 0) for r in results) / attempted if attempted else 0,
        "average_tokens_per_workflow": sum(int(r.get("total_tokens", 0) or 0) for r in results) / attempted if attempted else 0,
        "maximum_tokens_per_workflow": max((int(r.get("total_tokens", 0) or 0) for r in results), default=0),
        "errors": dict(Counter(str(r.get("error_type") or "none") for r in results)),
        "categories": category,
    }


def latency_summary(values: list[float]) -> dict:
    if not values:
        return {"count": 0, "mean": None, "p50": None, "p90": None, "p95": None, "min": None, "max": None}
    return {
        "count": len(values),
        "mean": statistics.fmean(values),
        "p50": percentile(values, 0.50),
        "p90": percentile(values, 0.90),
        "p95": percentile(values, 0.95),
        "min": min(values),
        "max": max(values),
    }


def save_metrics(path: Path, metrics: dict) -> None:
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(metrics, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    temp.replace(path)
