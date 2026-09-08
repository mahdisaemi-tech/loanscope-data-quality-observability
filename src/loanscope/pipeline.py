from __future__ import annotations

import csv
import json
import logging
import time
from contextlib import contextmanager
from datetime import date
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = PROJECT_ROOT / "data"
OUTPUT_DIR = PROJECT_ROOT / "output"

VALID_STATUSES = {"APPROVED", "REJECTED"}
REQUIRED_FIELDS = [
    "application_id",
    "application_date",
    "applicant_name",
    "ssn",
    "income",
    "employer",
    "status",
]
PLACEHOLDERS = {"unknown", "n/a", "none"}
DEFAULT_THRESHOLDS = {
    "rejection_rate_max": 0.10,
    "failed_quality_checks_max": 0,
    "duration_s_max": 60.0,
}


def read_csv(path: Path = DATA_DIR / "loan_applications.csv") -> list[dict]:
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def ensure_output_dir() -> Path:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    return OUTPUT_DIR


def has_required_fields(row: dict) -> bool:
    return all(row.get(field) not in (None, "") for field in REQUIRED_FIELDS)


def has_valid_income(row: dict) -> bool:
    try:
        return int(row.get("income", "")) > 0
    except (TypeError, ValueError):
        return False


def has_valid_ssn(row: dict) -> bool:
    parts = row.get("ssn", "").split("-")
    return (
        len(parts) == 4
        and [len(part) for part in parts] == [2, 6, 1, 3]
        and parts[0].isdigit()
        and parts[1].isdigit()
        and parts[2].isalpha()
        and parts[2].isupper()
        and parts[3].isdigit()
    )


def parse_application_date(row: dict) -> date | None:
    try:
        return date.fromisoformat(row.get("application_date", ""))
    except (TypeError, ValueError):
        return None


def check_completeness(rows: list[dict]) -> bool:
    return bool(rows) and all(has_required_fields(row) for row in rows)


def check_accuracy(rows: list[dict]) -> bool:
    return bool(rows) and all(
        str(row.get(field, "")).strip().lower() not in PLACEHOLDERS
        for row in rows
        for field in REQUIRED_FIELDS
    )


def check_consistency(rows: list[dict]) -> bool:
    return bool(rows) and all(has_valid_ssn(row) for row in rows)


def check_timeliness(rows: list[dict], max_age_days: int = 30, reference_date: date | None = None) -> bool:
    dates = [parse_application_date(row) for row in rows]
    if not dates or any(value is None for value in dates):
        return False
    today = reference_date or date.today()
    return all(0 <= (today - value).days <= max_age_days for value in dates if value is not None)


def check_uniqueness(rows: list[dict]) -> bool:
    ids = [row.get("application_id") for row in rows]
    return bool(rows) and len(ids) == len(set(ids))


def check_validity(rows: list[dict]) -> bool:
    return bool(rows) and all(row.get("status") in VALID_STATUSES and has_valid_income(row) for row in rows)


def quality_dimensions(rows: list[dict]) -> dict[str, bool]:
    return {
        "completeness": check_completeness(rows),
        "accuracy": check_accuracy(rows),
        "consistency": check_consistency(rows),
        "timeliness": check_timeliness(rows),
        "uniqueness": check_uniqueness(rows),
        "validity": check_validity(rows),
    }


def first_failed_dimension(rows: list[dict]) -> str:
    for dimension, passed in quality_dimensions(rows).items():
        if not passed:
            return dimension
    return ""


class JSONFormatter(logging.Formatter):
    _BUILTIN = set(logging.LogRecord("", 0, "", 0, "", (), None).__dict__) | {"message", "asctime"}

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp": self.formatTime(record, "%Y-%m-%dT%H:%M:%S"),
            "level": record.levelname,
            "stage": getattr(record, "stage", record.name),
            "message": record.getMessage(),
        }
        payload.update({k: v for k, v in record.__dict__.items() if k not in self._BUILTIN})
        return json.dumps(payload, default=str)


def get_logger(name: str = "loanscope", log_path: Path | None = None) -> logging.Logger:
    logger = logging.getLogger(name)
    logger.setLevel(logging.INFO)
    logger.handlers.clear()
    handler: logging.Handler = (
        logging.FileHandler(log_path, mode="w", encoding="utf-8") if log_path else logging.StreamHandler()
    )
    handler.setFormatter(JSONFormatter())
    logger.addHandler(handler)
    logger.propagate = False
    return logger


@contextmanager
def time_stage(stage: str, logger: logging.Logger):
    started = time.monotonic()
    extra: dict = {}
    try:
        yield extra
    finally:
        logger.info(
            "stage complete",
            extra={"stage": stage, "duration_ms": int((time.monotonic() - started) * 1000), **extra},
        )


def extract(logger: logging.Logger) -> list[dict]:
    with time_stage("extract", logger) as ctx:
        rows = read_csv()
        ctx["rows_in"] = 0
        ctx["rows_out"] = len(rows)
        return rows


def transform(rows: list[dict], logger: logging.Logger) -> tuple[list[dict], list[dict]]:
    with time_stage("transform", logger) as ctx:
        accepted = []
        rejected = []
        seen_ids = set()
        for row in rows:
            application_id = row.get("application_id")
            is_duplicate = application_id in seen_ids
            if application_id:
                seen_ids.add(application_id)
            if (
                has_required_fields(row)
                and not is_duplicate
                and has_valid_ssn(row)
                and has_valid_income(row)
                and row.get("status") in VALID_STATUSES
                and parse_application_date(row) is not None
            ):
                accepted.append(row)
            else:
                rejected.append(row)
        ctx["rows_in"] = len(rows)
        ctx["rows_out"] = len(accepted)
        ctx["rows_rejected"] = len(rejected)
        return accepted, rejected


def compute_metrics(rows: list[dict], accepted: list[dict], rejected: list[dict], duration_s: float) -> dict:
    quality = quality_dimensions(rows)
    failed = [name for name, passed in quality.items() if not passed]
    return {
        "row_count": len(rows),
        "accepted_rows": len(accepted),
        "rejected_rows": len(rejected),
        "rejection_rate": len(rejected) / len(rows) if rows else 0.0,
        "failed_quality_checks": len(failed),
        "first_failed_dimension": failed[0] if failed else "",
        "duration_s": float(duration_s),
        "quality": quality,
    }


def check_alerts(metrics: dict, thresholds: dict[str, float] = DEFAULT_THRESHOLDS) -> list[str]:
    alerts = []
    if metrics["rejection_rate"] > thresholds["rejection_rate_max"]:
        alerts.append(
            f"rejection_rate {metrics['rejection_rate']:.2%} > threshold {thresholds['rejection_rate_max']:.2%}"
        )
    if metrics["failed_quality_checks"] > thresholds["failed_quality_checks_max"]:
        alerts.append(
            f"failed_quality_checks {metrics['failed_quality_checks']} > threshold {thresholds['failed_quality_checks_max']}"
        )
    if metrics["duration_s"] > thresholds["duration_s_max"]:
        alerts.append(
            f"duration_s {metrics['duration_s']:.1f}s > threshold {thresholds['duration_s_max']:.1f}s"
        )
    return alerts


def summarise_log_lines(path: Path) -> dict[str, int]:
    counts: dict[str, int] = {}
    with open(path, encoding="utf-8") as f:
        for line in f:
            if line.strip():
                stage = json.loads(line).get("stage")
                counts[stage] = counts.get(stage, 0) + 1
    return counts


def rejection_rate_from_log(path: Path) -> float:
    latest = None
    with open(path, encoding="utf-8") as f:
        for line in f:
            if line.strip():
                event = json.loads(line)
                if event.get("stage") == "transform":
                    latest = event
    if not latest or not latest.get("rows_in"):
        return 0.0
    return latest.get("rows_rejected", 0) / latest["rows_in"]


def run_pipeline() -> dict[str, str | list[str]]:
    output_dir = ensure_output_dir()
    log_path = output_dir / "pipeline.log"
    metrics_path = output_dir / "metrics.json"
    logger = get_logger(log_path=log_path)

    started = time.monotonic()
    rows = extract(logger)
    accepted, rejected = transform(rows, logger)
    metrics = compute_metrics(rows, accepted, rejected, time.monotonic() - started)
    alerts = check_alerts(metrics)

    if alerts:
        logger.info("alert records generated", extra={"stage": "alert", "alerts": alerts})

    metrics_path.write_text(json.dumps({"metrics": metrics, "alerts": alerts}, indent=2), encoding="utf-8")
    return {"log": str(log_path), "metrics": str(metrics_path), "alerts": alerts}
