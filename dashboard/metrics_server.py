"""
Observability dashboard: reads every run log in run_logs/*.jsonl and renders
per-run reliability metrics plus the full decision-lineage audit trail.

Run:
    python dashboard/metrics_server.py
    -> open http://localhost:8500
"""
from __future__ import annotations

import json
from pathlib import Path

from flask import Flask, render_template_string

APP_ROOT = Path(__file__).parent.parent
RUN_LOGS_DIR = APP_ROOT / "run_logs"

app = Flask(__name__)

TEMPLATE = """
<!doctype html>
<html>
<head>
  <title>Agentic SDLC Orchestrator - Observability</title>
  <style>
    body { font-family: -apple-system, Segoe UI, Roboto, sans-serif; margin: 2rem; background: #0f1117; color: #e6e6e6; }
    h1 { font-size: 1.4rem; }
    table { border-collapse: collapse; width: 100%; margin-bottom: 2rem; }
    th, td { border: 1px solid #333; padding: 6px 10px; text-align: left; font-size: 0.85rem; }
    th { background: #1b1e27; }
    tr:nth-child(even) { background: #161822; }
    .run-card { background: #171a22; border: 1px solid #2a2e3a; border-radius: 8px; padding: 1rem; margin-bottom: 1.5rem; }
    .metric { display: inline-block; margin-right: 1.5rem; }
    .metric b { color: #7fd1ff; }
  </style>
</head>
<body>
  <h1>Agentic SDLC Orchestrator -- Observability Dashboard</h1>
  <p>{{ runs|length }} run(s) found in run_logs/</p>

  {% for run in runs %}
  <div class="run-card">
    <h3>{{ run.run_id }}</h3>
    <div class="metric"><b>Success rate:</b> {{ (run.metrics.get('success_rate', 0) * 100) | round(1) }}%</div>
    <div class="metric"><b>Retry freq:</b> {{ (run.metrics.get('retry_frequency', 0) * 100) | round(1) }}%</div>
    <div class="metric"><b>Rollback freq:</b> {{ (run.metrics.get('rollback_frequency', 0) * 100) | round(1) }}%</div>
    <div class="metric"><b>MTTR:</b> {{ run.metrics.get('mttr_seconds', 0) }}s</div>
    <div class="metric"><b>E2E latency:</b> {{ run.metrics.get('end_to_end_latency_seconds', 0) }}s</div>

    <table>
      <tr><th>Event</th><th>Node</th><th>Detail</th></tr>
      {% for e in run.events %}
      <tr>
        <td>{{ e.event }}</td>
        <td>{{ e.payload.get('node', '') }}</td>
        <td>{{ e.payload_short }}</td>
      </tr>
      {% endfor %}
    </table>
  </div>
  {% endfor %}
</body>
</html>
"""


def _load_runs():
    runs = []
    for path in sorted(RUN_LOGS_DIR.glob("*.jsonl")):
        events = []
        metrics = {}
        with open(path) as f:
            for line in f:
                if not line.strip():
                    continue
                rec = json.loads(line)
                if rec["event"] == "RUN_END":
                    metrics = rec["payload"]
                payload_short = json.dumps({k: v for k, v in rec["payload"].items() if k != "trace"})
                if len(payload_short) > 160:
                    payload_short = payload_short[:160] + "..."
                events.append({**rec, "payload_short": payload_short})
        runs.append({"run_id": path.stem, "events": events, "metrics": metrics})
    return list(reversed(runs))


@app.route("/")
def index():
    return render_template_string(TEMPLATE, runs=_load_runs())


@app.route("/api/runs")
def api_runs():
    return {"runs": _load_runs()}


if __name__ == "__main__":
    app.run(port=8500, debug=False)
