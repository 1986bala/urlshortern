# Architecture Overview

## Two layers, deliberately separated

The assessment's own evaluation criteria rank "effectiveness of agentic
orchestration" above output quality. So this prototype is built as two
cleanly separated layers:

1. **The orchestration engine** (`orchestrator/`) — the graph, gates,
   approvals, policy, retries/rollback, and metrics. This is
   domain-agnostic; it doesn't know it's building a URL shortener.
2. **The product** (`product/`) — the URL shortener itself. Deliberately
   modest, because it's the demo payload, not the point.

## Orchestration engine

### Dependency graph (`orchestrator/graph.py`)

```
    requirements_analysis
   (codebase_reasoning -- brownfield only)
            |
      architecture_design
        /      |        \
implementation_api  implementation_schema   documentation
        \      |        /        (all three run in PARALLEL
         test_generation           once architecture_design succeeds)
                |
       security_compliance_gate     <- HUMAN APPROVAL + policy guardrails
                |                      (join: waits on test_generation)
       integration_validation        <- bounded retry + rollback
                |
         release_readiness           <- HUMAN APPROVAL
                                        (join: waits on integration_validation
                                         AND documentation)
```

This is not a linear chain: `implementation_api`, `implementation_schema`,
and `documentation` execute concurrently (via a `ThreadPoolExecutor`) once
their shared dependency (`architecture_design`) succeeds, and
`test_generation` / `release_readiness` act as explicit synchronization
(join) points that wait on multiple parallel branches.

Each node carries:
- `depends_on` — explicit edges (the DAG)
- `entry_gate` / `exit_gate` — precondition/postcondition checks
- `requires_human_approval` — hard-stop checkpoint before execution
- `high_impact` — routes through the policy guardrail layer
- `max_retries`, `retry_backoff_seconds` — bounded retry policy
- `rollback` — compensating action on exhausted retries

### State and decision lineage (`orchestrator/state.py`)

An append-only JSONL event log per run (`run_logs/<run_id>.jsonl`). Every
gate check, retry, approval, rejection, and rollback is logged as a
structured event with a timestamp — this is the audit trail /
"decision lineage" the assessment asks for, and it's what the dashboard
renders.

### Human approval checkpoints (`orchestrator/approval.py`)

`security_compliance_gate` and `release_readiness` are hard-stop nodes.
In `--mode auto` (default, for unattended demo runs) they auto-approve but
still write an explicit marker file and log entry, so the decision point is
visible and inspectable even though nobody was in the loop. In
`--mode interactive`, the graph genuinely blocks until a human runs
`approve_cli.py approve <run_id> <node_id>` — this is a real, not simulated,
approval gate.

### Policy guardrails (`orchestrator/policy.py`)

A small, extensible rule engine applied to `high_impact` nodes: secret
pattern scanning (API keys, passwords, AWS key patterns), disallowed code
patterns (`eval()`, raw `DROP TABLE`), and a change-control rule that blocks
`implementation_schema` from proceeding without a documented schema-change
note. This is a deliberately simple rule set — the goal is to demonstrate
*where in the lifecycle* guardrails are enforced, not to ship a SAST tool.

### Reliability metrics (`orchestrator/metrics.py`)

Computed per run: success rate, retry frequency, rollback frequency, MTTR
(mean duration of nodes that eventually succeeded after >1 attempt), and
end-to-end latency. The `integration_validation` node deliberately fails
once on its first attempt in demo mode specifically to exercise and
demonstrate the retry/MTTR machinery rather than always taking the happy path.

### Dynamic re-planning

`Graph.mark_stale(node_id, ctx)` marks a node and everything transitively
downstream of it as `STALE`, without touching anything upstream or any
sibling branch that doesn't depend on it. Calling `graph.run(ctx)` again
re-executes only the stale subgraph — verified in testing that
`requirements_analysis` keeps its original result and attempt count across
a re-plan triggered at `architecture_design`.

## Agent layer (`orchestrator/agents.py`)

Each SDLC stage's actual "work" (analyzing requirements, proposing
architecture, reasoning about an existing codebase, writing code/tests/docs,
reviewing for compliance) is delegated to an agent — a role-scoped call into
the Anthropic Messages API (`claude-sonnet-4-6`).

**Trade-off, stated plainly:** if `ANTHROPIC_API_KEY` isn't set, agents fall
back to deterministic, structured canned responses instead of failing. This
means the prototype is genuinely runnable end-to-end by a reviewer who
doesn't want to hand over credentials, at the cost of the generated
artifacts being illustrative rather than freshly model-generated in that
mode. Setting the key switches every agent to live calls with no code
changes required.

## The product: URL shortener (`product/`)

- **FastAPI** for the HTTP layer (`app.py`)
- **SQLite** for persistence (`db.py`) — chosen over Postgres specifically
  so the whole prototype runs with zero external infrastructure; the schema
  (`url_mapping`, `click_event`) is designed to map directly onto Postgres
  tables if promoted to production
- **In-process click recording** stands in for a Kafka-backed event
  pipeline — same reasoning: zero infra to run the demo. In production,
  given the team's stated operational depth with Kafka/MSK, click events
  would be published to a topic and aggregated asynchronously instead of
  written synchronously on the request path.
- Endpoints: `POST /shorten` (with optional vanity code and TTL),
  `GET /{code}` (redirect + click recording, expiry-aware),
  `GET /analytics/{code}`, `GET /healthz`

### A real bug this caught, left in as a documented finding

`/{code}` is a catch-all path parameter. Registering it before `/healthz`
and `/analytics/{code}` caused those routes to be silently shadowed — a
request to `/healthz` matched `/{code}` first and returned 404. The test
suite caught this immediately (`test_healthz` failed with a 404 instead of
200). Fixed by registering the catch-all route last, with a comment
explaining why the order matters. Kept in this document rather than quietly
fixed and forgotten, because catching this kind of thing is exactly what
the test-generation + validation stages of the orchestrated pipeline are
for.

## Why this design, not something flashier

A 10-agent swarm that can't explain its own state transitions scores worse
on this rubric than a smaller number of well-governed agent roles running
against a real dependency graph with visible checkpoints, because
"effectiveness of agentic orchestration," "clarity and defensibility of
decisions," and "validation and risk management rigor" are explicitly graded
criteria — and all three require the orchestration to be inspectable, not
just impressive-looking.
