"""
CLI for a human reviewer to approve or reject a pending checkpoint when the
orchestrator is run in --mode interactive.

Usage:
    python -m orchestrator.approve_cli approve <run_id> <node_id>
    python -m orchestrator.approve_cli reject  <run_id> <node_id>
"""
import sys
from pathlib import Path


def main():
    if len(sys.argv) != 4 or sys.argv[1] not in ("approve", "reject"):
        print(__doc__)
        sys.exit(1)
    action, run_id, node_id = sys.argv[1], sys.argv[2], sys.argv[3]
    run_dir = Path("approvals") / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    suffix = "approved" if action == "approve" else "rejected"
    marker = run_dir / f"{node_id}.{suffix}"
    marker.write_text(f"{action}d via CLI\n")
    print(f"Wrote {marker}")


if __name__ == "__main__":
    main()
