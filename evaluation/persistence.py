"""Run directories, append-safe JSONL/CSV output, and resume progress."""

from __future__ import annotations

import csv
import json
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path


class RunPersistence:
    def __init__(self, base_results_dir: Path, run_id: str | None = None):
        self.base_results_dir = base_results_dir
        timestamp = datetime.now(timezone.utc)
        default_id = f"run_{timestamp.strftime('%Y_%m_%d')}_{timestamp.strftime('%H%M%S')}_{uuid.uuid4().hex[:6]}"
        self.run_id = run_id or default_id
        self.run_dir = base_results_dir / self.run_id
        self.run_dir.mkdir(parents=True, exist_ok=True)
        self.raw_path = self.run_dir / "raw_results.jsonl"
        self.csv_path = self.run_dir / "benchmark_results.csv"
        self.progress_path = self.run_dir / "evaluation_progress.json"
        self.metrics_path = self.run_dir / "metrics.json"
        self.summary_path = self.run_dir / "summary.md"
        self.quality_path = self.run_dir / "quality_review.csv"
        self._lock = threading.Lock()

    def append_result(self, result: dict) -> None:
        with self._lock:
            with self.raw_path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(result, ensure_ascii=False) + "\n")
            fieldnames = [
                "test_id", "category", "complexity", "goal", "timestamp", "status",
                "json_valid", "schema_compliant", "workflow_latency_seconds",
                "error_type", "exception_message", "retry_count", "api_request_count", "prompt_tokens", "completion_tokens",
                "total_tokens", "usage_source", "generated_output",
            ]
            exists = self.csv_path.exists()
            with self.csv_path.open("a", encoding="utf-8", newline="") as handle:
                writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
                if not exists:
                    writer.writeheader()
                writer.writerow(result)

    def save_progress(self, completed_ids: list[str], pending_ids: list[str], metadata: dict | None = None) -> None:
        temp = self.progress_path.with_suffix(".tmp")
        payload = {
            "run_id": self.run_id,
            "completed_test_ids": completed_ids,
            "pending_test_ids": pending_ids,
            "updated_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "metadata": metadata or {},
        }
        temp.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        temp.replace(self.progress_path)

    def load_results(self) -> list[dict]:
        if not self.raw_path.exists():
            return []
        rows: list[dict] = []
        for line in self.raw_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                rows.append(json.loads(line))
        return rows
