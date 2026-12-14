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

## Batch workflow

- Default 20-prompt daily batch: 20 prompts × the conservative 4,500-token workflow reservation = 90,000 estimated tokens.
- Groq provider ceilings for the configured model: 10 RPM, 100 RPD, 8,000 TPM, and 200,000 TPD.

```powershell
python -m evaluation.runner --resume --batch
python -m evaluation.runner --resume --batch --limit 20
```

Run `--batch` once per day for five days. It limits a resumed run to 20 prompts. Keep the 80-second workflow interval; it reduces TPM pressure but does not reset TPD.

## Category-separated five-day evaluation commands

```powershell
# Day 1 — Personal Productivity
python -m evaluation.runner --mode full --category "Personal Productivity" --limit 20

# Day 2 — Study and Learning Plans
python -m evaluation.runner --mode full --category "Study and Learning Plans" --limit 20

# Day 3 — Software and Project Planning
python -m evaluation.runner --mode full --category "Software and Project Planning" --limit 20

# Day 4 — Event and Workshop Planning
python -m evaluation.runner --mode full --category "Event and Workshop Planning" --limit 20

# Day 5 — Business and Product Launch Planning
python -m evaluation.runner --mode full --category "Business and Product Launch Planning" --limit 20
```

Use each command once per day after the provider TPD reset. Do not add `--resume` unless resuming that category in an existing run.

## Combine five daily runs

After Day 5, pass the five category run directory names explicitly:

```powershell
python -m evaluation.combine \
  run_YYYY_MM_DD_PERSONAL \
  run_YYYY_MM_DD_STUDY \
  run_YYYY_MM_DD_SOFTWARE \
  run_YYYY_MM_DD_EVENT \
  run_YYYY_MM_DD_BUSINESS
```

Or combine the five latest run directories:

```powershell
python -m evaluation.combine --latest 5
```

The combined command:
- de-duplicates prompt IDs
- recalculates overall success, JSON, schema, latency, and category metrics
- creates a new `run_*` directory
- creates `raw_results.jsonl`, `benchmark_results.csv`, `metrics.json`, `summary.md`, and `quality_review.csv`
