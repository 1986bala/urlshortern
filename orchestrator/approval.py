"""
Human-in-the-loop approval checkpoints.

Two modes:
  - "auto":  for unattended demo runs, auto-approves after logging the
    checkpoint was hit (still fully visible in the audit trail).
  - "interactive": blocks and polls for an approval file the reviewer
    creates, e.g.:  approvals/<run_id>/<node_id>.approved
    or a rejection: approvals/<run_id>/<node_id>.rejected
    A CLI helper (orchestrator/approve_cli.py) creates these files.
"""
from __future__ import annotations

import time
from pathlib import Path


class ApprovalGate:
    def __init__(self, approvals_dir: str = "approvals", poll_seconds: float = 1.0, timeout_seconds: float = 120.0):
        self.approvals_dir = Path(approvals_dir)
        self.approvals_dir.mkdir(parents=True, exist_ok=True)
        self.poll_seconds = poll_seconds
        self.timeout_seconds = timeout_seconds

    def request_approval(self, run_id: str, node_id: str, mode: str) -> bool:
        run_dir = self.approvals_dir / run_id
        run_dir.mkdir(parents=True, exist_ok=True)

        if mode == "auto":
            (run_dir / f"{node_id}.auto_approved").write_text(
                "auto-approved by demo mode (no interactive reviewer attached)\n"
            )
            return True

        deadline = time.time() + self.timeout_seconds
        approve_marker = run_dir / f"{node_id}.approved"
        reject_marker = run_dir / f"{node_id}.rejected"
        while time.time() < deadline:
            if approve_marker.exists():
                return True
            if reject_marker.exists():
                return False
            time.sleep(self.poll_seconds)
        return False
