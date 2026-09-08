import json
from datetime import date
from pathlib import Path

from loanscope.dashboard import build_dashboard
from loanscope.pipeline import (
    DATA_DIR,
    check_alerts,
    check_timeliness,
    compute_metrics,
    first_failed_dimension,
    get_logger,
    quality_dimensions,
    read_csv,
    rejection_rate_from_log,
    run_pipeline,
    summarise_log_lines,
    transform,
)


def test_quality_dimensions_on_seed_data():
    result = quality_dimensions(read_csv(DATA_DIR / "loan_applications.csv"))

    assert result == {
        "completeness": False,
        "accuracy": True,
        "consistency": True,
        "timeliness": False,
        "uniqueness": False,
        "validity": False,
    }
    assert first_failed_dimension(read_csv(DATA_DIR / "loan_applications.csv")) == "completeness"


def test_check_timeliness_uses_reference_date():
    base_row = {"application_date": "2026-09-03"}

    assert check_timeliness([base_row], reference_date=date(2026, 10, 3))
    assert not check_timeliness([base_row], reference_date=date(2026, 10, 4))
    assert not check_timeliness([{"application_date": "2026-09-04"}], reference_date=date(2026, 9, 3))


def test_transform_logs_rejected_rows(tmp_path):
    logger = get_logger("test.transform", tmp_path / "pipeline.log")
    rows = [
        {
            "application_id": "LA100",
            "application_date": "2026-09-03",
            "applicant_name": "Anke",
            "ssn": "65-170839-W-001",
            "income": "72000",
            "employer": "Siemens AG",
            "status": "APPROVED",
        },
        {
            "application_id": "LA101",
            "application_date": "2026-09-03",
            "applicant_name": "",
            "ssn": "65-170839-W-002",
            "income": "72000",
            "employer": "Siemens AG",
            "status": "APPROVED",
        },
        {
            "application_id": "LA102",
            "application_date": "2026-09-03",
            "applicant_name": "Bernd",
            "ssn": "65-170839-W-003",
            "income": "0",
            "employer": "SAP SE",
            "status": "APPROVED",
        },
    ]
    accepted, rejected = transform(rows, logger)

    assert accepted == [rows[0]]
    assert rejected == rows[1:]
    event = json.loads((tmp_path / "pipeline.log").read_text(encoding="utf-8"))
    assert event["rows_in"] == 3
    assert event["rows_out"] == 1
    assert event["rows_rejected"] == 2


def test_metrics_and_alerts_include_quality_failures():
    rows = read_csv(DATA_DIR / "loan_applications.csv")
    metrics = compute_metrics(rows, rows[:-2], rows[-2:], duration_s=1.0)
    alerts = check_alerts(metrics)

    assert metrics["failed_quality_checks"] == 4
    assert metrics["first_failed_dimension"] == "completeness"
    assert any("failed_quality_checks" in alert for alert in alerts)


def test_run_pipeline_writes_metrics_and_logs():
    result = run_pipeline()
    log_path = Path(result["log"])
    metrics_path = Path(result["metrics"])

    assert log_path.exists()
    assert metrics_path.exists()
    assert summarise_log_lines(log_path) == {"extract": 1, "transform": 1, "alert": 1}
    assert (
        rejection_rate_from_log(log_path)
        == json.loads(metrics_path.read_text(encoding="utf-8"))["metrics"]["rejection_rate"]
    )


def test_build_dashboard_writes_html():
    result = run_pipeline()
    dashboard_path = build_dashboard(Path(result["metrics"]))
    html = dashboard_path.read_text(encoding="utf-8")

    assert "LoanScope Data Quality Dashboard" in html
    assert "Rejection rate" in html
    assert "completeness" in html
