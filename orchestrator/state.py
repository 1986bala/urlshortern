"""
Audit-grade, append-only state/lineage store.

Every gate check, retry, approval, rollback, and node transition is logged
here as a structured event. This is the "decision lineage" required by the
assessment (traceability + observability across the run).
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from threading import Lock


class StateStore:
    def __init__(self, log_dir: str = "run_logs"):
        self.log_dir = Path(log_dir)
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self._lock = Lock()

    def _path(self, run_id: str) -> Path:
        return self.log_dir / f"{run_id}.jsonl"

    def log_event(self, run_id: str, event_type: str, payload: dict):
        record = {"ts": time.time(), "run_id": run_id, "event": event_type, "payload": payload}
        with self._lock:
            with open(self._path(run_id), "a") as f:
                f.write(json.dumps(record, default=str) + "\n")

    def read_run(self, run_id: str):
        path = self._path(run_id)
        if not path.exists():
            return []
        with open(path) as f:
            return [json.loads(line) for line in f if line.strip()]

    def list_runs(self):
        return sorted(p.stem for p in self.log_dir.glob("*.jsonl"))
