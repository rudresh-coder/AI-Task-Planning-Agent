"""Human quality-review CSV generation and scoring."""

from __future__ import annotations

import csv
from pathlib import Path

FIELDS = [
    "test_id", "category", "complexity", "goal", "generated_agenda",
    "generated_checklist", "generated_timeline", "clarity_score",
    "actionability_score", "timeline_realism_score", "average_score", "reviewer_comments",
]


def create_quality_review_csv(path: Path, results: list[dict], limit: int = 30) -> None:
    selected: list[dict] = []
    by_category: dict[str, list[dict]] = {}
    for row in results:
        if row.get("status") == "success" and row.get("generated_output"):
            by_category.setdefault(str(row.get("category")), []).append(row)
    for category_rows in by_category.values():
        selected.extend(category_rows[: max(1, limit // max(1, len(by_category)))])
    selected = selected[:limit]

    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        for row in selected:
            output = row.get("generated_output") or {}
            writer.writerow({
                "test_id": row.get("test_id"),
                "category": row.get("category"),
                "complexity": row.get("complexity"),
                "goal": row.get("goal"),
                "generated_agenda": " | ".join(output.get("agenda", [])),
                "generated_checklist": " | ".join(output.get("checklist", [])),
                "generated_timeline": " | ".join(output.get("timeline", [])),
            })


def calculate_human_quality(path: Path) -> dict:
    if not path.exists():
        return {"reviewed": 0, "clarity": None, "actionability": None, "timeline_realism": None, "overall": None}
    with path.open("r", encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    scores = {"clarity": [], "actionability": [], "timeline_realism": [], "overall": []}
    for row in rows:
        try:
            c = float(row["clarity_score"])
            a = float(row["actionability_score"])
            t = float(row["timeline_realism_score"])
        except (KeyError, TypeError, ValueError):
            continue
        if all(1 <= value <= 5 for value in (c, a, t)):
            scores["clarity"].append(c)
            scores["actionability"].append(a)
            scores["timeline_realism"].append(t)
            scores["overall"].append((c + a + t) / 3)
    mean = lambda values: sum(values) / len(values) if values else None
    return {
        "reviewed": len(scores["overall"]),
        "clarity": mean(scores["clarity"]),
        "actionability": mean(scores["actionability"]),
        "timeline_realism": mean(scores["timeline_realism"]),
        "overall": mean(scores["overall"]),
    }
