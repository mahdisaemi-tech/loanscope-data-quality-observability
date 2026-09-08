# LoanScope Data Quality & Observability

A project that validates a fully synthetic loan-application dataset, emits structured pipeline logs, computes operational metrics, and generates alert records when quality or runtime thresholds fail.

## What it shows

- data quality dimensions: completeness, placeholder accuracy checks, consistency, run-date-based timeliness, uniqueness, validity
- structured JSON logs for extract and transform stages
- operational metrics: row counts, rejection rate, failed quality checks, duration
- alert records for quality failures, rejection rate, and slow runs
- lightweight HTML dashboard generated from pipeline metrics
- small, testable Python pipeline with no external service dependency

## Architecture

```mermaid
flowchart LR
    csv[data/loan_applications.csv] --> extract[extract]
    extract --> transform[transform]
    transform --> accepted[accepted rows]
    transform --> rejected[rejected rows]
    csv --> quality[quality_dimensions]
    accepted --> metrics[compute_metrics]
    rejected --> metrics
    quality --> metrics
    metrics --> alerts[check_alerts]
    metrics --> metrics_json[output/metrics.json]
    metrics_json --> dashboard[output/dashboard.html]
    extract --> log[output/pipeline.log]
    transform --> log
    alerts --> log
```

## Run

```bash
uv sync --dev
uv run pytest tests -q
uv run python -m loanscope
uv run python -m loanscope.dashboard
```

The pipeline writes:

- `output/pipeline.log`: JSON log lines by stage
- `output/metrics.json`: metrics and alerts
- `output/dashboard.html`: lightweight quality dashboard


## Dashboard Preview

The generated dashboard summarizes pipeline health, rejected rows, quality checks, and generated alert records.

![LoanScope dashboard](docs/images/loanscope-dashboard.png)

## Local Checks

Use these shell checks before publishing changes:

```bash
uv run pytest tests -q
uv run ruff check src tests
```

Keep generated runtime output out of Git: `.venv/`, `.pytest_cache/`, `__pycache__/`, and `output/`.

