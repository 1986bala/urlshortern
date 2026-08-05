# Agentic SDLC Orchestrator — URL Shortener Assessment

A working prototype of an agentic orchestration layer that drives a URL
shortener product through the full SDLC (requirements → design →
implementation → test → governance → validation → release) with a real
dependency graph, human approval checkpoints, policy guardrails, retries,
rollback, and audit-grade observability.

## What this is

- **`orchestrator/`** — the agentic orchestration engine (the assessment's
  "critical differentiator"). Not a demo app with a for-loop; a real
  dependency-graph executor.
- **`product/`** — the URL shortener itself (FastAPI + SQLite): the target
  system the orchestrator builds/modifies across the three scenarios.
- **`dashboard/`** — a small observability UI reading the audit/decision log.
- **`run_logs/`** — sample decision-lineage logs from three demo runs
  (greenfield / brownfield / ambiguous), already generated so you can inspect
  them without re-running anything.

## Setup

```bash
pip install -r requirements.txt
```

No database server, message broker, or API key is required to run the demo
(see "Offline mode" below).

## Running the three required scenarios

```bash
# Greenfield: build the URL shortener from a one-line requirement
python -m orchestrator.runner --scenario greenfield

# Brownfield: add vanity codes + link expiry to the existing shortener
python -m orchestrator.runner --scenario brownfield

# Ambiguous: "make the analytics better" -- watch it detect ambiguity,
# generate clarifying questions, and document assumptions instead of guessing
python -m orchestrator.runner --scenario ambiguous
```

Each run prints node-by-node status, reliability metrics, and the path to
its full decision-lineage log under `run_logs/<run_id>.jsonl`.

### Interactive human-approval mode

By default runs use `--mode auto`, which auto-approves checkpoints (still
fully logged) so the whole thing runs unattended. To actually sit in the
approval seat:

```bash
python -m orchestrator.runner --scenario greenfield --mode interactive --run-id demo1
# in another terminal, once it pauses at a checkpoint:
python -m orchestrator.approve_cli approve demo1 security_compliance_gate
python -m orchestrator.approve_cli approve demo1 release_readiness
```

### Dynamic re-planning demo

```python
from orchestrator.approval import ApprovalGate
from orchestrator.graph import ExecutionContext, Graph
from orchestrator.metrics import MetricsCollector
from orchestrator.policy import PolicyGate
from orchestrator.sdlc_nodes import build_nodes
from orchestrator.state import StateStore

state = StateStore()
nodes = build_nodes("greenfield")
graph = Graph(nodes, ApprovalGate(), PolicyGate(), MetricsCollector())
ctx = ExecutionContext("replan-demo", "Build a URL shortener", state)
graph.run(ctx)

# Simulate an upstream change (e.g. the requirement was clarified) --
# only architecture_design and everything downstream re-executes;
# requirements_analysis is untouched.
graph.mark_stale("architecture_design", ctx)
graph.run(ctx)
```

## Running the URL shortener product directly

```bash
uvicorn product.app:app --reload --port 8000
```

```bash
curl -X POST localhost:8000/shorten -H "Content-Type: application/json" \
  -d '{"target_url": "https://example.com", "vanity_code": "demo1"}'
curl -L localhost:8000/demo1
curl localhost:8000/analytics/demo1
```

## Running the tests

```bash
python -m pytest product/tests/ -v
```

9 tests covering: health check, shorten+redirect, URL validation, vanity
codes (including collision handling), 404 on unknown codes, 410 on expired
links, and click/referrer analytics.

## Observability dashboard

```bash
python dashboard/metrics_server.py
# open http://localhost:8500
```

Reads every file in `run_logs/` and renders per-run reliability metrics
(success rate, retry/rollback frequency, MTTR, end-to-end latency) plus the
full event-by-event decision lineage.

## Offline mode (no API key required)

Every agent role (requirements analyst, architect, coder, tester, reviewer,
etc.) is a thin wrapper around a call to the Anthropic API. If
`ANTHROPIC_API_KEY` is not set, agents fall back to deterministic,
structured canned output (see `orchestrator/agents.py`) so the full
prototype is runnable and reproducible with zero external dependencies. Set
the key to switch every agent to live model calls:

```bash
export ANTHROPIC_API_KEY=sk-ant-...
python -m orchestrator.runner --scenario ambiguous
```

See `ARCHITECTURE.md` for the design and `SUMMARY.md` for the full
engineering summary, risks, assumptions, and limitations.
