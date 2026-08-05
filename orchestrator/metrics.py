"""
Reliability metrics required by the assessment: success rate, retry/rollback
frequency, MTTR (approximated as mean duration of nodes that succeeded after
>1 attempt), and end-to-end latency.
"""
from __future__ import annotations

from orchestrator.graph import NodeStatus


class MetricsCollector:
    def summarize(self, nodes: dict, start_time: float, end_time: float) -> dict:
        total = len(nodes)
        succeeded = [n for n in nodes.values() if n.status == NodeStatus.SUCCEEDED]
        failed = [n for n in nodes.values() if n.status == NodeStatus.FAILED]
        rolled_back = [n for n in nodes.values() if n.status == NodeStatus.ROLLED_BACK]
        retried = [n for n in nodes.values() if n.attempts > 1]

        recovered = [n for n in succeeded if n.attempts > 1]
        mttr = (
            sum((n.finished_at - n.started_at) for n in recovered) / len(recovered)
            if recovered else 0.0
        )

        return {
            "total_nodes": total,
            "succeeded": len(succeeded),
            "failed": len(failed),
            "rolled_back": len(rolled_back),
            "success_rate": round(len(succeeded) / total, 4) if total else 0.0,
            "retry_frequency": round(len(retried) / total, 4) if total else 0.0,
            "rollback_frequency": round(len(rolled_back) / total, 4) if total else 0.0,
            "mttr_seconds": round(mttr, 3),
            "end_to_end_latency_seconds": round(end_time - start_time, 3),
        }
