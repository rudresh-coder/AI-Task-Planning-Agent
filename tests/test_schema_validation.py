import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from planner_service import parse_plan_response, validate_plan_schema


def test_valid_json_and_schema():
    data = parse_plan_response('{"agenda":["A"],"checklist":["Task: Do it"],"timeline":["Day 1: Start"]}')
    assert validate_plan_schema(data)


def test_markdown_code_fence_removed():
    data = parse_plan_response('```json\n{"agenda":["A"],"checklist":["C"],"timeline":["T"]}\n```')
    assert validate_plan_schema(data)


def test_invalid_json():
    try:
        parse_plan_response('{not json}')
        assert False
    except ValueError:
        assert True


def test_missing_key():
    assert not validate_plan_schema({"agenda":[],"checklist":[]})


def test_unexpected_key():
    assert not validate_plan_schema({"agenda":["A"],"checklist":["C"],"timeline":["T"],"extra":[]})


def test_invalid_value_type():
    assert not validate_plan_schema({"agenda":["A"],"checklist":"C","timeline":["T"]})


def test_empty_output():
    assert not validate_plan_schema({"agenda":[],"checklist":[],"timeline":[]})
