import json

from evaluation.persistence import RunPersistence
from evaluation.runner import execute_prompt
from evaluation.litellm_callback import EvaluationLiteLLMCallback
from evaluation.rate_limiter import RollingRateLimiter
from evaluation.usage_tracker import UsageTracker


def test_save_result_after_each_case(tmp_path):
    run = RunPersistence(tmp_path)
    row = {"test_id":"T1","category":"Study","complexity":"easy","goal":"Learn Python","timestamp":"2026-01-01T00:00:00Z","status":"success","json_valid":True,"schema_compliant":True,"workflow_latency_seconds":1.0,"error_type":"none","api_request_count":4,"prompt_tokens":100,"completion_tokens":200,"total_tokens":300,"usage_source":"provider","generated_output":{"agenda":["A"],"checklist":["C"],"timeline":["T"]}}
    run.append_result(row)
    assert run.load_results()[0]["test_id"] == "T1"
    assert run.csv_path.exists()


def test_resume_progress(tmp_path):
    run = RunPersistence(tmp_path)
    run.save_progress(["A"], ["B"], {"mode":"smoke"})
    data = json.loads(run.progress_path.read_text(encoding="utf-8"))
    assert data["completed_test_ids"] == ["A"]
    assert data["pending_test_ids"] == ["B"]


def test_mocked_workflow_execution(tmp_path):
    tracker = UsageTracker(tmp_path / "ledger.json")
    limiter = RollingRateLimiter(tracker, now_fn=lambda: 1000.0)
    callback = EvaluationLiteLLMCallback(limiter)

    def fake_generate(goal):
        return {"agenda":["Agenda"],"checklist":["Checklist: Step"],"timeline":["Day 1: Start"]}

    row = execute_prompt({"id":"A_001","category":"Personal","complexity":"easy","goal":"Plan a week"}, fake_generate, callback)
    assert row["status"] == "success"
    assert row["json_valid"] is True
    assert row["schema_compliant"] is True
