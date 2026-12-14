import json

from evaluation.combine import load_combined_results


def test_combined_results_deduplicate_test_ids(tmp_path):
    first = tmp_path / "run_first"
    second = tmp_path / "run_second"
    first.mkdir()
    second.mkdir()

    (first / "raw_results.jsonl").write_text(
        json.dumps({"test_id": "A_001", "status": "failed"}) + "\n",
        encoding="utf-8",
    )
    (second / "raw_results.jsonl").write_text(
        json.dumps({"test_id": "A_001", "status": "success"}) + "\n"
        + json.dumps({"test_id": "B_001", "status": "success"}) + "\n",
        encoding="utf-8",
    )

    results = load_combined_results([first, second])

    assert len(results) == 2
    assert {row["test_id"]: row["status"] for row in results} == {
        "A_001": "success",
        "B_001": "success",
    }
