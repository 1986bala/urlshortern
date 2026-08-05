"""
Dependency-graph execution engine for the agentic SDLC orchestrator.

Design goals (mapped to assessment requirement #4):
  - Explicit dependency graph with entry/exit gates
  - Sequential AND parallel paths with synchronization (join on dependencies)
  - Cross-stage context + decision lineage preserved via StateStore
  - Human approval checkpoints for high-impact nodes
  - Bounded retries, fallback, rollback, safe-stop
  - Dynamic re-planning when upstream outputs change (mark_stale / replan)
"""
from __future__ import annotations

import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from enum import Enum
from typing import Callable, Optional

from orchestrator.state import StateStore


class NodeStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    WAITING_APPROVAL = "waiting_approval"
    SUCCEEDED = "succeeded!"
    FAILED = "failed"
    ROLLED_BACK = "rolled_back"
    SKIPPED = "skipped"
    STALE = "stale"


@dataclass
class Node:
    id: str
    stage: str
    executor: Callable[["ExecutionContext"], dict]
    depends_on: list = field(default_factory=list)
    entry_gate: Optional[Callable] = None
    exit_gate: Optional[Callable] = None
    requires_human_approval: bool = False
    max_retries: int = 2
    retry_backoff_seconds: float = 0.5
    rollback: Optional[Callable] = None
    high_impact: bool = False

    status: NodeStatus = NodeStatus.PENDING
    attempts: int = 0
    result: Optional[dict] = None
    started_at: Optional[float] = None
    finished_at: Optional[float] = None


class ExecutionContext:
    """Carries cross-stage context and decision lineage across the run."""

    def __init__(self, run_id: str, requirement_text: str, state: StateStore, mode: str = "auto"):
        self.run_id = run_id
        self.requirement_text = requirement_text
        self.state = state
        self.mode = mode  # "auto" (demo auto-approve) or "interactive" (waits on approval files)
        self.artifacts: dict = {}
        self.shared: dict = {}

    def set_artifact(self, node_id: str, artifact: dict):
        self.artifacts[node_id] = artifact

    def get_artifact(self, node_id: str):
        return self.artifacts.get(node_id)


class Graph:
    def __init__(self, nodes, approval_gate, policy_gate, metrics):
        self.nodes = {n.id: n for n in nodes}
        self.approval_gate = approval_gate
        self.policy_gate = policy_gate
        self.metrics = metrics
        self._safe_stop = False

    def trigger_safe_stop(self, reason: str, ctx: ExecutionContext):
        self._safe_stop = True
        ctx.state.log_event(ctx.run_id, "SAFE_STOP", {"reason": reason})

    def mark_stale(self, node_id: str, ctx: ExecutionContext):
        """Dynamic re-planning: mark a node and all its downstream dependents stale."""
        to_mark = {node_id}
        changed = True
        while changed:
            changed = False
            for n in self.nodes.values():
                if n.id in to_mark:
                    continue
                if any(dep in to_mark for dep in n.depends_on):
                    to_mark.add(n.id)
                    changed = True
        for nid in to_mark:
            self.nodes[nid].status = NodeStatus.STALE
            self.nodes[nid].result = None
            self.nodes[nid].attempts = 0
        ctx.state.log_event(ctx.run_id, "REPLAN_MARK_STALE", {"nodes": sorted(to_mark)})
        return to_mark

    def _ready_nodes(self):
        ready = []
        for n in self.nodes.values():
            if n.status not in (NodeStatus.PENDING, NodeStatus.STALE):
                continue
            deps = [self.nodes[d] for d in n.depends_on]
            if all(d.status == NodeStatus.SUCCEEDED for d in deps):
                ready.append(n)
        return ready

    def _execute_node(self, node: Node, ctx: ExecutionContext) -> Node:
        node.status = NodeStatus.RUNNING
        node.started_at = time.time()
        ctx.state.log_event(ctx.run_id, "NODE_START", {"node": node.id, "stage": node.stage})

        if node.entry_gate and not node.entry_gate(ctx):
            node.status = NodeStatus.FAILED
            node.finished_at = time.time()
            ctx.state.log_event(ctx.run_id, "ENTRY_GATE_FAILED", {"node": node.id})
            return node

        if node.high_impact and not self.policy_gate.check(node, ctx):
            node.status = NodeStatus.FAILED
            node.finished_at = time.time()
            ctx.state.log_event(ctx.run_id, "POLICY_GATE_BLOCKED", {"node": node.id})
            return node

        if node.requires_human_approval:
            node.status = NodeStatus.WAITING_APPROVAL
            ctx.state.log_event(ctx.run_id, "AWAITING_APPROVAL", {"node": node.id})
            approved = self.approval_gate.request_approval(ctx.run_id, node.id, ctx.mode)
            if not approved:
                node.status = NodeStatus.FAILED
                node.finished_at = time.time()
                ctx.state.log_event(ctx.run_id, "APPROVAL_DENIED", {"node": node.id})
                return node
            ctx.state.log_event(ctx.run_id, "APPROVAL_GRANTED", {"node": node.id})

        last_error = None
        for attempt in range(1, node.max_retries + 2):
            node.attempts = attempt
            try:
                result = node.executor(ctx)
                if node.exit_gate and not node.exit_gate(ctx, result):
                    raise RuntimeError(f"exit_gate failed for node {node.id}")
                node.result = result
                node.status = NodeStatus.SUCCEEDED
                ctx.set_artifact(node.id, result)
                node.finished_at = time.time()
                ctx.state.log_event(ctx.run_id, "NODE_SUCCESS", {
                    "node": node.id, "attempt": attempt,
                    "duration_s": round(node.finished_at - node.started_at, 3),
                })
                return node
            except Exception as e:  # noqa: BLE001
                last_error = str(e)
                ctx.state.log_event(ctx.run_id, "NODE_RETRY" if attempt <= node.max_retries else "NODE_FAILED", {
                    "node": node.id, "attempt": attempt, "error": last_error,
                    "trace": traceback.format_exc(limit=2),
                })
                if attempt <= node.max_retries:
                    time.sleep(node.retry_backoff_seconds)
                    continue
                break

        node.status = NodeStatus.FAILED
        node.finished_at = time.time()
        if node.rollback:
            try:
                node.rollback(ctx)
                node.status = NodeStatus.ROLLED_BACK
                ctx.state.log_event(ctx.run_id, "ROLLBACK_EXECUTED", {"node": node.id})
            except Exception as e:  # noqa: BLE001
                ctx.state.log_event(ctx.run_id, "ROLLBACK_FAILED", {"node": node.id, "error": str(e)})
        return node

    def run(self, ctx: ExecutionContext, max_workers: int = 4) -> dict:
        start_time = time.time()
        ctx.state.log_event(ctx.run_id, "RUN_START", {"requirement": ctx.requirement_text})

        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            in_flight = {}
            while True:
                if self._safe_stop:
                    for n in self.nodes.values():
                        if n.status in (NodeStatus.PENDING, NodeStatus.STALE):
                            n.status = NodeStatus.SKIPPED
                    break

                ready = [n for n in self._ready_nodes() if n.id not in in_flight]
                for n in ready:
                    fut = pool.submit(self._execute_node, n, ctx)
                    in_flight[n.id] = fut

                if not in_flight:
                    break

                done_ids = []
                for nid, fut in list(in_flight.items()):
                    if fut.done():
                        fut.result()
                        done_ids.append(nid)
                for nid in done_ids:
                    del in_flight[nid]

                if not done_ids:
                    time.sleep(0.05)
                    continue

                for nid in done_ids:
                    n = self.nodes[nid]
                    if n.status == NodeStatus.FAILED and n.high_impact:
                        self.trigger_safe_stop(f"high_impact node {nid} failed", ctx)

        end_time = time.time()
        summary = self.metrics.summarize(self.nodes, start_time, end_time)
        ctx.state.log_event(ctx.run_id, "RUN_END", summary)
        return summary
