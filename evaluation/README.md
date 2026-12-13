# Evaluation Framework

This package evaluates the real `generate_plan()` workflow without generating prompts or quality scores through another LLM.

## Safety model

- Default limits are below Groq ceilings: 20 RPM, 700 RPD, 6,000 TPM, and 150,000 TPD.
- The provider ceilings remain absolute: 30 RPM, 1,000 RPD, 8,000 TPM, 200,000 TPD.
- Request and token usage are persisted in `evaluation/results/usage_ledger.json`.
- Corrupted or unreadable ledgers require explicit recovery; the framework never silently resets usage.
- LiteLLM callbacks are used for actual usage and a pre-call LiteLLM callback performs the safest available actual-request preflight. CrewAI's workflow-level estimate is an additional conservative guard.

## Commands

```powershell
python -m evaluation.runner --mode calibration
python -m evaluation.runner --mode smoke
python -m evaluation.runner --mode standard
python -m evaluation.runner --mode full
python -m evaluation.runner --mode full --limit 5
python -m evaluation.runner --resume
python -m pytest tests -q
```

Unit tests never call Groq. Live API calls begin only when a live benchmark command is explicitly run.

## Human quality review

After a run, open `evaluation/results/<run-id>/quality_review.csv`. Enter `1`–`5` in the three score columns and optional comments. Run the benchmark report command again or use `quality_review.calculate_human_quality()` to calculate averages.

## Interpret usage

- Provider-reported usage is authoritative.
- Estimated usage is explicitly marked and is used for preflight only.
- Workflow latency excludes quota waiting time.
- API request count counts underlying LiteLLM/CrewAI calls, retries, and failures.
- Prompt count is the number of benchmark workflows, not API requests.
