"""Combine multiple evaluation run directories into one final report."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from .persistence import RunPersistence
from .runner import generate_summary, load_prompts
from .quality_review import create_quality_review_csv, calculate_human_quality
from .rate_limiter import RollingRateLimiter
from .usage_tracker import UsageTracker


ROOT = Path(__file__).resolve().parent.parent
RESULTS_DIR = ROOT / "evaluation" / "results"
LEDGER_PATH = RESULTS_DIR / "usage_ledger.json"


def resolve_run_directories(run_names: list[str], latest: int | None) -> list[Path]:
    if latest:
        available = [
            path for path in RESULTS_DIR.iterdir()
            if path.is_dir() and path.name.startswith("run_")
        ]
        return sorted(available, key=lambda path: path.stat().st_mtime)[-latest:]

    resolved: list[Path] = []
    for name in run_names:
        path = Path(name)
        if not path.is_absolute():
            path = RESULTS_DIR / name
        if not path.is_dir():
            raise FileNotFoundError(f"Evaluation run directory not found: {path}")
        resolved.append(path)
    return resolved


def load_combined_results(run_dirs: list[Path]) -> list[dict]:
    by_test_id: dict[str, dict] = {}

    for run_dir in run_dirs:
        raw_path = run_dir / "raw_results.jsonl"
        if not raw_path.exists():
            continue
        for line in raw_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            test_id = str(row.get("test_id"))
            by_test_id[test_id] = row

    return list(by_test_id.values())


def combine_runs(run_dirs: list[Path]) -> RunPersistence:
    results = load_combined_results(run_dirs)
    prompts = load_prompts()

    combined = RunPersistence(RESULTS_DIR)
    for row in results:
        combined.append_result(row)

    completed_ids = [str(row["test_id"]) for row in results]
    completed_set = set(completed_ids)
    pending_ids = [prompt["id"] for prompt in prompts if prompt["id"] not in completed_set]
    combined.save_progress(
        completed_ids,
        pending_ids,
        {"mode": "combined", "source_runs": [path.name for path in run_dirs]},
    )

    create_quality_review_csv(combined.quality_path, results)
    human_quality = calculate_human_quality(combined.quality_path)
    tracker = UsageTracker(LEDGER_PATH)
    tracker.load()
    limiter = RollingRateLimiter(tracker)
    generate_summary(combined, prompts, results, limiter, human_quality)
    return combined


def main() -> None:
    parser = argparse.ArgumentParser(description="Combine evaluation runs into a final report")
    parser.add_argument("runs", nargs="*", help="Run directory names or absolute paths")
    parser.add_argument("--latest", type=int, default=None, help="Combine the latest N run directories")
    args = parser.parse_args()

    if args.latest is None and not args.runs:
        parser.error("Provide run names or use --latest N")

    run_dirs = resolve_run_directories(args.runs, args.latest)
    combined = combine_runs(run_dirs)
    print("Combined run ID:", combined.run_id)
    print("Source runs:", ", ".join(path.name for path in run_dirs))
    print("Final report:", combined.summary_path)


if __name__ == "__main__":
    main()
