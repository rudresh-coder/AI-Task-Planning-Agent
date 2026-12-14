"""Quota-aware live and mocked execution of the real AI Task Planner workflow."""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from planner_service import generate_plan, parse_plan_response, validate_plan_schema

from .config import (
    EVAL_CALIBRATION_PROMPTS,
    EVAL_MAX_RETRIES,
    EVAL_PROMPTS_PER_DAY,
    EVAL_SAFETY_MARGIN,
    EVAL_WORKFLOW_INTERVAL,
    MODEL,
    warnings_for_config,
)
from .litellm_callback import EvaluationLiteLLMCallback
from .metrics import aggregate_results, save_metrics
from .persistence import RunPersistence
from .quality_review import create_quality_review_csv
from .rate_limiter import QuotaBlock, RollingRateLimiter
from .usage_tracker import LedgerRecoveryRequired, UsageTracker

RESULTS_DIR = ROOT / "evaluation" / "results"
LEDGER_PATH = RESULTS_DIR / "usage_ledger.json"
PROMPTS_PATH = ROOT / "evaluation" / "test_prompts.json"


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def load_prompts() -> list[dict]:
    data = json.loads(PROMPTS_PATH.read_text(encoding="utf-8"))
    if len(data) != 100:
        raise RuntimeError(f"Expected 100 benchmark prompts, found {len(data)}")
    ids = [row["id"] for row in data]
    if len(ids) != len(set(ids)):
        raise RuntimeError("Benchmark prompt IDs must be unique")
    return data


def install_litellm_callback(callback: EvaluationLiteLLMCallback) -> None:
    try:
        import litellm
        existing = list(getattr(litellm, "callbacks", []) or [])
        if callback not in existing:
            litellm.callbacks = [callback, *existing]
    except Exception:
        # The workflow can still run; the callback limitation is documented in the report.
        return


def classify_error(exc: Exception) -> str:
    text = str(exc).lower()
    if "429" in text or "rate limit" in text or "quota" in text:
        return "rate_limit"
    if "401" in text or "403" in text or "auth" in text:
        return "authentication_error"
    if "timeout" in text:
        return "timeout"
    if "network" in text or "connection" in text:
        return "network_error"
    if "model" in text:
        return "invalid_model"
    if "json" in text:
        return "invalid_json"
    if "schema" in text:
        return "schema_validation"
    return "other_workflow_error"


def execute_prompt(prompt: dict, generate: Callable[[str], dict], callback: EvaluationLiteLLMCallback) -> dict:
    callback.reset_workflow()
    started = time.perf_counter()
    result: dict | None = None
    status = "failed"
    error_type = None
    json_valid = False
    schema_compliant = False
    structured_received = False
    exception_message = None
    retry_count = 0

    while True:
        try:
            result = generate(prompt["goal"])
            structured_received = isinstance(result, dict)
            if structured_received:
                json_valid = True
                schema_compliant = validate_plan_schema(result)
                if not schema_compliant:
                    error_type = "schema_validation"
                    raise ValueError("Generated output failed the production schema")
            else:
                error_type = "invalid_json"
                raise ValueError("Workflow did not return a structured dictionary")
            status = "success"
            break
        except ValueError as exc:
            error_type = classify_error(exc)
            exception_message = f"{type(exc).__name__}: {str(exc)}"
            if "valid JSON" in str(exc):
                json_valid = False
            break
        except Exception as exc:
            error_type = classify_error(exc)
            exception_message = f"{type(exc).__name__}: {str(exc)}"

            if error_type == "rate_limit" and retry_count < EVAL_MAX_RETRIES:
                retry_match = re.search(r"try again in ([0-9]+(?:\.[0-9]+)?)s", str(exc), re.IGNORECASE)
                retry_seconds = float(retry_match.group(1)) if retry_match else 3.2
                retry_seconds = min(retry_seconds + 0.5, 60.0)
                print(f"Rate limit encountered; safely waiting {retry_seconds:.2f}s before one controlled retry.")
                time.sleep(retry_seconds)
                retry_count += 1
                continue
            break

    if exception_message:
        print(f"Underlying failure: {exception_message}")

    elapsed = time.perf_counter() - started
    estimated_total = callback.total_tokens if callback.total_tokens else max(1, 4 * 900)
    usage_source = callback.usage_source if callback.request_count else "missing"
    return {
        "test_id": prompt["id"],
        "category": prompt["category"],
        "complexity": prompt["complexity"],
        "goal": prompt["goal"],
        "timestamp": utc_now(),
        "status": status,
        "structured_response_received": structured_received,
        "json_valid": json_valid,
        "schema_compliant": schema_compliant,
        "workflow_latency_seconds": elapsed,
        "error_type": error_type,
        "exception_message": exception_message,
        "retry_count": retry_count,
        "api_request_count": callback.request_count,
        "prompt_tokens": callback.prompt_tokens,
        "completion_tokens": callback.completion_tokens,
        "total_tokens": callback.total_tokens,
        "usage_source": usage_source,
        "estimated_total_tokens_fallback": 0 if callback.total_tokens else estimated_total,
        "generated_output": result,
    }


def get_run_for_resume(base: Path) -> RunPersistence:
    runs = [p for p in base.iterdir() if p.is_dir() and p.name.startswith("run_")] if base.exists() else []
    if not runs:
        raise RuntimeError("No existing evaluation run found. Start calibration or another mode first.")
    latest = max(runs, key=lambda p: p.stat().st_mtime)
    progress = latest / "evaluation_progress.json"
    if progress.exists():
        data = json.loads(progress.read_text(encoding="utf-8"))
        return RunPersistence(base, run_id=data["run_id"])
    return RunPersistence(base, run_id=latest.name)


def generate_summary(run: RunPersistence, prompts: list[dict], results: list[dict], limiter: RollingRateLimiter, human_quality: dict) -> None:
    metrics = aggregate_results(results)
    status = limiter.status()
    completed_ids = {row["test_id"] for row in results}
    attempted = len(results)
    pending = [prompt["id"] for prompt in prompts if prompt["id"] not in completed_ids]
    complexity = {}
    for row in prompts:
        level = row["complexity"]
        complexity[level] = complexity.get(level, 0) + 1
    categories = sorted({row["category"] for row in prompts})

    def display(value):
        return "Pending" if value is None else f"{value:.2f}"

    lat = metrics["latency"]["all"]
    quality_row = {
        "Human quality score": display(human_quality["overall"]),
        "Reviewed N": str(human_quality["reviewed"]),
    }

    lines = [
        "# AI Task Planner Agent Evaluation Summary",
        "",
        "## A. Evaluation overview",
        f"- Project: AI Task Planner Agent",
        f"- Model: `{MODEL}`",
        "- Provider: Groq via LiteLLM/CrewAI",
        f"- Evaluation date: {datetime.now(timezone.utc).date().isoformat()}",
        f"- Run ID: `{run.run_id}`",
        f"- Total prompts attempted: {attempted}",
        f"- Successful workflows: {metrics['successful_workflows']}",
        f"- Failed workflows: {metrics['failed_workflows']}",
        f"- Pending prompts: {len(pending)}",
        f"- Categories: {', '.join(categories)}",
        f"- Complexity distribution: {json.dumps(complexity, sort_keys=True)}",
        "",
        "## B. API utilization",
        f"- Underlying API requests: {metrics['api_requests']}",
        f"- Prompt tokens: {metrics['prompt_tokens']} (provider-reported or missing)",
        f"- Completion tokens: {metrics['completion_tokens']} (provider-reported or missing)",
        f"- Total tokens: {metrics['total_tokens']} (provider-reported or missing)",
        f"- Average requests/workflow: {metrics['average_requests_per_workflow']:.2f}",
        f"- Average tokens/workflow: {metrics['average_tokens_per_workflow']:.2f}",
        f"- Maximum tokens/workflow: {metrics['maximum_tokens_per_workflow']}",
        f"- Remaining 24-hour token budget: {status['remaining_tokens_day']}",
        f"- Remaining 24-hour request budget: {status['remaining_requests_day']}",
        "",
        "## C. Main evaluation metrics",
        "",
        "| Metric | Result | Sample Size |",
        "|---|---:|---:|",
        f"| JSON validity rate | {metrics['json_validity_percent']:.2f}% | {metrics['structured_responses_received']} structured responses |",
        f"| Schema compliance rate | {metrics['schema_compliance_percent_of_attempted']:.2f}% | {attempted} attempted workflows |",
        f"| Mean latency | {display(lat['mean'])} seconds | {lat['count']} workflows |",
        f"| p50 latency | {display(lat['p50'])} seconds | {lat['count']} workflows |",
        f"| p95 latency | {display(lat['p95'])} seconds | {lat['count']} workflows |",
        f"| Failure rate | {metrics['failure_rate_percent']:.2f}% | {attempted} attempted workflows |",
        f"| Duplicate-submit prevention | Not measured (unit-test metric) | 0 live submissions |",
        f"| Human quality score | {quality_row['Human quality score']} | {quality_row['Reviewed N']} reviewed |",
        "",
        "## D. Category-wise results",
        "",
        "| Category | Attempted | Success Rate | Schema Compliance | Mean Latency (s) |",
        "|---|---:|---:|---:|---:|",
    ]
    for name, values in sorted(metrics["categories"].items()):
        mean = values["mean_latency_seconds"]
        lines.append(f"| {name} | {values['attempted']} | {values['success_rate']:.2f}% | {values['schema_compliance']:.2f}% | {display(mean)} |")

    lines.extend([
        "",
        "## E. Error analysis",
        f"- Error counts: `{json.dumps(metrics['errors'], sort_keys=True)}`",
        f"- Malformed JSON responses: {sum(r.get('structured_response_received') is True and r.get('json_valid') is False for r in results)}",
        f"- Schema failures: {sum(r.get('error_type') == 'schema_validation' for r in results)}",
        f"- API errors: {sum(r.get('error_type') in {'api_error','network_error','timeout','authentication_error','invalid_model','rate_limit'} for r in results)}",
        "- Rate-limit and quota-protection events: recorded through the usage ledger and interrupted-run status.",
        "",
        "## F. Quality evaluation",
        f"- Average clarity: {display(human_quality['clarity'])}",
        f"- Average actionability: {display(human_quality['actionability'])}",
        f"- Average timeline realism: {display(human_quality['timeline_realism'])}",
        f"- Overall average: {display(human_quality['overall'])}",
        f"- Reviewed outputs: {human_quality['reviewed']}",
        "",
        "## G. Evaluation limitations",
        "- Provider-reported usage is authoritative; estimated values are never presented as actual usage.",
        "- Calibration requires at least three live workflows and is not a statistically reliable p95 estimate.",
        "- LiteLLM callbacks may not expose provider usage in every installed/CrewAI call version.",
        "- Workflow latency is server-side `perf_counter()` time and does not prove browser paint completion.",
        f"- Safety margin: {EVAL_SAFETY_MARGIN:.2f}; configured maximum retries: {EVAL_MAX_RETRIES}.",
        "- Unrelated external usage is not visible unless it is recorded in the shared ledger.",
    ])
    run.summary_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    save_metrics(run.metrics_path, metrics)


def run_benchmark(mode: str, limit: int | None, resume: bool = False, recover_ledger: bool = False, generate: Callable[[str], dict] | None = None, batch: bool = False, category: str | None = None) -> RunPersistence:
    prompts = load_prompts()
    tracker = UsageTracker(LEDGER_PATH)
    if not recover_ledger:
        tracker.load()  # raises safely if corrupted
    limiter = RollingRateLimiter(tracker)

    if resume:
        run = get_run_for_resume(RESULTS_DIR)
        existing = run.load_results()
        planned_ids = {row["test_id"] for row in existing}
        remaining = [prompt for prompt in prompts if prompt["id"] not in planned_ids]
    else:
        run = RunPersistence(RESULTS_DIR)
        existing = []
        planned_ids = set()
        remaining = prompts

    if category:
        remaining = [prompt for prompt in remaining if prompt["category"] == category]

    if mode == "calibration":
        selected = remaining[:EVAL_CALIBRATION_PROMPTS]
    elif mode == "smoke":
        selected = remaining[:5]
    elif mode == "standard":
        selected = remaining[:10]
    else:
        selected = remaining[:100]
    if batch:
        limit = EVAL_PROMPTS_PER_DAY

    if limit is not None:
        selected = selected[:limit]

    print(f"Model: {MODEL}")
    print(f"Mode: {mode}")
    print(f"Run ID: {run.run_id}")
    print(f"Prompts planned: {len(selected)}")
    print(f"Category: {category or 'all'}")
    status = limiter.status()
    print(f"Recorded rolling-minute usage: requests={status['minute_requests']}, tokens={status['minute_tokens']}")
    print(f"Recorded rolling-24-hour usage: requests={status['day_requests']}, tokens={status['day_tokens']}")
    print(f"Remaining configured budget: requests/day={status['remaining_requests_day']}, tokens/day={status['remaining_tokens_day']}")

    callback = EvaluationLiteLLMCallback(limiter)
    install_litellm_callback(callback)
    if generate is None:
        generate = generate_plan

    results = existing
    interrupted_reason = None
    for prompt in selected:
        try:
            limiter.reserve_workflow(estimated_requests=4, estimated_tokens=4500)
        except QuotaBlock as exc:
            interrupted_reason = exc.reason
            break

        print(f"Running {prompt['id']} | {prompt['category']} | completed={len(results)}")
        row = execute_prompt(prompt, generate, callback)
        results.append(row)
        run.append_result(row)
        completed = [r["test_id"] for r in results]
        pending = [p["id"] for p in prompts if p["id"] not in set(completed)]
        run.save_progress(completed, pending, {"mode": mode, "interrupted_reason": interrupted_reason, "model": MODEL})
        print(f"Status={row['status']} latency={row['workflow_latency_seconds']:.2f}s actual_requests={row['api_request_count']} actual_tokens={row['total_tokens']}")

        current = limiter.status()
        print(f"Remaining: requests={current['remaining_requests_day']}, tokens={current['remaining_tokens_day']}; minute tokens={current['remaining_tokens_minute']}")

        if prompt is not selected[-1]:
            print(f"Waiting {EVAL_WORKFLOW_INTERVAL:.1f}s before the next workflow to protect Groq TPM limits...")
            time.sleep(EVAL_WORKFLOW_INTERVAL)

    from .quality_review import calculate_human_quality
    create_quality_review_csv(run.quality_path, results)
    human = calculate_human_quality(run.quality_path)
    completed = [r["test_id"] for r in results]
    pending = [p["id"] for p in prompts if p["id"] not in set(completed)]
    run.save_progress(completed, pending, {"mode": mode, "interrupted_reason": interrupted_reason, "model": MODEL})
    generate_summary(run, prompts, results, limiter, human)

    if interrupted_reason:
        print(f"Evaluation paused safely: {interrupted_reason}")
        print("Resume manually with: python -m evaluation.runner --resume")
    else:
        print(f"Evaluation report: {run.summary_path}")
    return run


def main() -> None:
    parser = argparse.ArgumentParser(description="AI Task Planner quota-aware evaluator")
    parser.add_argument("--mode", choices=["calibration", "smoke", "standard", "full"], default="calibration")
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--recover-ledger", action="store_true", help="Explicitly acknowledge and replace a corrupted usage ledger")
    parser.add_argument("--batch", action="store_true", help="Run at most the configured prompts-per-day batch size")
    parser.add_argument("--category", choices=[
        "Personal Productivity",
        "Study and Learning Plans",
        "Software and Project Planning",
        "Event and Workshop Planning",
        "Business and Product Launch Planning",
    ], default=None)
    args = parser.parse_args()

    for warning in warnings_for_config():
        print(f"WARNING: {warning}")

    if args.recover_ledger:
        LEDGER_PATH.write_text("[]\n", encoding="utf-8")
        print("Explicit recovery: usage ledger reset to an empty array. Unknown prior usage is not recoverable.")

    try:
        run_benchmark(args.mode, args.limit, resume=args.resume, batch=args.batch, category=args.category)
    except LedgerRecoveryRequired as exc:
        print(str(exc))
        print("Run again with --recover-ledger only after confirming it is safe to reset unknown usage.")
        raise SystemExit(2)


if __name__ == "__main__":
    main()
