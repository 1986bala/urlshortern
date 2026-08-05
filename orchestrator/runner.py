"""
CLI entrypoint for the orchestrator.

Usage:
    python -m orchestrator.runner --scenario greenfield
    python -m orchestrator.runner --scenario brownfield --requirement "Add vanity codes and link expiry"
    python -m orchestrator.runner --scenario ambiguous --requirement "Make the analytics better"
    python -m orchestrator.runner --scenario greenfield --mode interactive
"""
from __future__ import annotations

import argparse
import json
import uuid

from orchestrator.approval import ApprovalGate
from orchestrator.graph import ExecutionContext, Graph
from orchestrator.metrics import MetricsCollector
from orchestrator.policy import PolicyGate
from orchestrator.sdlc_nodes import build_nodes
from orchestrator.state import StateStore

DEFAULT_REQUIREMENTS = {
    "greenfield": "Build a URL shortener service with a shorten API, a redirect API, "
                  "and a click-analytics API.",
    "brownfield": "Add custom vanity short codes and link expiry to the existing URL shortener service.",
    "ambiguous": "Make the analytics better.",
}


def main(argv=None):
    parser = argparse.ArgumentParser(description="Agentic SDLC Orchestrator")
    parser.add_argument("--scenario", choices=["greenfield", "brownfield", "ambiguous"], required=True)
    parser.add_argument("--requirement", default=None)
    parser.add_argument("--mode", choices=["auto", "interactive"], default="auto")
    parser.add_argument("--run-id", default=None)
    args = parser.parse_args(argv)

    requirement = args.requirement or DEFAULT_REQUIREMENTS[args.scenario]
    run_id = args.run_id or f"{args.scenario}-{uuid.uuid4().hex[:8]}"

    state = StateStore()
    approval = ApprovalGate()
    policy = PolicyGate()
    metrics = MetricsCollector()

    nodes = build_nodes(args.scenario)
    graph = Graph(nodes, approval_gate=approval, policy_gate=policy, metrics=metrics)
    ctx = ExecutionContext(run_id=run_id, requirement_text=requirement, state=state, mode=args.mode)

    print(f"\n=== Run {run_id} | scenario={args.scenario} | mode={args.mode} ===")
    print(f"Requirement: {requirement}\n")
    if args.mode == "interactive":
        print("Interactive mode: when a node hits an approval checkpoint, approve it with:")
        print(f"  python -m orchestrator.approve_cli approve {run_id} <node_id>\n")

    summary = graph.run(ctx)

    print("\n--- Node results ---")
    for node in nodes:
        print(f"  {node.id:28s} [{node.stage:12s}] -> {node.status.value} (attempts={node.attempts})")

    print("\n--- Reliability metrics ---")
    print(json.dumps(summary, indent=2))

    print(f"\nFull decision lineage: run_logs/{run_id}.jsonl")
    return summary


if __name__ == "__main__":
    main()
