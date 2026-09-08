from __future__ import annotations

import json
from html import escape
from pathlib import Path

from loanscope.pipeline import OUTPUT_DIR, run_pipeline


def render_dashboard(payload: dict) -> str:
    metrics = payload["metrics"]
    alerts = payload["alerts"]
    quality_rows = "".join(
        f"<tr><td>{escape(name)}</td><td>{'PASS' if passed else 'FAIL'}</td></tr>"
        for name, passed in metrics["quality"].items()
    )
    alert_items = "".join(f"<li>{escape(alert)}</li>" for alert in alerts) or "<li>No alerts</li>"

    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>LoanScope Data Quality Dashboard</title>
  <style>
    body {{ font-family: Arial, sans-serif; margin: 32px; color: #1f2937; }}
    .metrics {{ display: grid; grid-template-columns: repeat(4, minmax(140px, 1fr)); gap: 12px; }}
    .metric {{ border: 1px solid #d1d5db; border-radius: 6px; padding: 14px; }}
    .metric strong {{ display: block; font-size: 24px; margin-top: 6px; }}
    table {{ border-collapse: collapse; margin-top: 24px; min-width: 360px; }}
    th, td {{ border: 1px solid #d1d5db; padding: 8px 10px; text-align: left; }}
    th {{ background: #f3f4f6; }}
  </style>
</head>
<body>
  <h1>LoanScope Data Quality Dashboard</h1>
  <section class="metrics">
    <div class="metric">Rows<strong>{metrics["row_count"]}</strong></div>
    <div class="metric">Accepted<strong>{metrics["accepted_rows"]}</strong></div>
    <div class="metric">Rejected<strong>{metrics["rejected_rows"]}</strong></div>
    <div class="metric">Rejection rate<strong>{metrics["rejection_rate"]:.1%}</strong></div>
  </section>

  <h2>Quality checks</h2>
  <table>
    <thead><tr><th>Dimension</th><th>Status</th></tr></thead>
    <tbody>{quality_rows}</tbody>
  </table>

  <h2>Alerts</h2>
  <ul>{alert_items}</ul>
</body>
</html>
"""


def build_dashboard(metrics_path: Path | None = None, output_path: Path | None = None) -> Path:
    if metrics_path is None:
        result = run_pipeline()
        metrics_path = Path(result["metrics"])
    if output_path is None:
        output_path = OUTPUT_DIR / "dashboard.html"

    payload = json.loads(metrics_path.read_text(encoding="utf-8"))
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(render_dashboard(payload), encoding="utf-8")
    return output_path


if __name__ == "__main__":
    print(build_dashboard())
