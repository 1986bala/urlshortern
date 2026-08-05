# Final Engineering Summary

## Plan and rationale

The assessment's evaluation criteria weight "effectiveness of agentic
orchestration" and "workflow orchestration" above raw output quality, and
explicitly call orchestration the "critical differentiator." The plan,
therefore, was to spend the majority of engineering effort on a genuinely
stateful, governed dependency-graph executor (`orchestrator/`), and to keep
the URL shortener itself (`product/`) deliberately modest — real,
tested, and runnable, but not gold-plated, since it exists to demonstrate
the orchestrator rather than the reverse.

Sequencing:
1. Build the graph engine first (nodes, edges, gates, parallel execution,
   retries, rollback, safe-stop) as the spine.
2. Stand up the URL shortener skeleton in parallel.
3. Wire the two together for the greenfield scenario end-to-end.
4. Layer in governance (approvals, policy guardrails, decision lineage).
5. Add the brownfield and ambiguous scenarios.
6. Add observability (dashboard, metrics) and this documentation.

## Artifacts delivered

- `orchestrator/` — graph engine, state/lineage store, approval gate, policy
  guardrails, metrics collector, agent layer, SDLC node definitions, CLI runner
- `product/` — FastAPI URL shortener (shorten/redirect/analytics/healthz),
  SQLite persistence, Pydantic request/response models
- `product/tests/test_app.py` — 9 passing tests covering the happy path,
  validation, vanity-code collisions, 404/410 handling, and click analytics
- `dashboard/metrics_server.py` — Flask UI rendering per-run reliability
  metrics and the full decision-lineage event log
- `run_logs/*.jsonl` — three pre-generated sample runs (greenfield,
  brownfield, ambiguous), all at 100% node success rate, with the
  `integration_validation` node's retry visible in each
- `README.md`, `ARCHITECTURE.md`, this `SUMMARY.md`

## The three required scenarios

| Scenario | Requirement used | What it demonstrates |
|---|---|---|
| Greenfield | "Build a URL shortener service with shorten/redirect/analytics APIs" | Full 9-node graph from a clear one-line spec |
| Brownfield | "Add custom vanity short codes and link expiry to the existing service" | Extra `codebase_reasoning` node identifies impacted modules/APIs before any code changes |
| Ambiguous | "Make the analytics better" | `requirements_analysis` detects the ambiguity, lists clarifying questions, and documents assumptions rather than guessing silently |

## Risks, trade-offs, and validation

- **SQLite instead of Postgres, in-process events instead of Kafka.**
  Chosen so the prototype runs with zero external infrastructure. Both are
  schema/interface-compatible with a production swap — documented in
  `ARCHITECTURE.md` rather than treated as a hidden shortcut.
- **Offline agent fallback.** If no `ANTHROPIC_API_KEY` is set, agents
  return deterministic canned output instead of live model calls. This keeps
  the prototype reproducible and reviewable without credentials, at the cost
  of those outputs being illustrative rather than freshly generated in that
  mode. Setting the key flips every agent to live calls with no code change.
- **Simulated transient failure in `integration_validation`.** In `--mode
  auto`, this node deliberately fails once on its first attempt so the
  retry/MTTR machinery is actually exercised in every demo run rather than
  only in theory. This is a demo aid, not production behavior — flagged in
  code comments.
- **Policy guardrails are a small rule set** (secret-pattern scanning, a
  couple of disallowed-pattern checks, one change-control rule), not a full
  SAST/DLP tool. The point was to demonstrate where and how guardrails are
  wired into the lifecycle, not to ship a production scanner.
- **Human approval in `--mode auto` is auto-approved but fully logged**,
  including a marker file, so the checkpoint is real and inspectable even
  though no human sat in the loop for the unattended demo run. `--mode
  interactive` makes the block genuine, gated on `approve_cli.py`.
- **A real bug was found and fixed during development**, not swept under
  the rug: `/{code}` (a catch-all route) was registered before `/healthz`
  and `/analytics/{code}`, silently shadowing both. The test suite caught it
  (`test_healthz` failed with 404 instead of 200). Documented in
  `ARCHITECTURE.md` because it's a good example of the test-generation and
  validation stages doing their job.

## Assumptions

- Standard REST semantics (JSON bodies, conventional HTTP status codes)
  where the requirement didn't specify otherwise.
- Short codes are alphanumeric, 7 characters by default; vanity codes are
  alphanumeric, 3-32 characters.
- Expired-link redirects return `410 Gone` rather than `404`, to distinguish
  "existed but expired" from "never existed" for the client.
- Thread-based concurrency (`ThreadPoolExecutor`) is sufficient to
  demonstrate parallel/synchronized execution at this scale; a production
  version driving real long-running agent calls would likely move to
  `asyncio` or a task queue (Celery/Temporal) for better resource usage
  under load.

## Limitations

- The policy guardrail rule set is illustrative, not exhaustive.
- Rollback in `integration_validation` is a logged no-op in this prototype
  (would restore a previous commit/branch/deployment in production) since
  there's no real deployment target to roll back against here.
- The dashboard reads flat files rather than a real metrics store /
  time-series database; fine for a handful of demo runs, would need
  Prometheus/Grafana or similar at production scale.
- No authentication/authorization layer on either the orchestrator's API
  surface or the URL shortener itself — out of scope for a 2-3 day
  prototype, but would be a prerequisite for any real deployment.
- Retry/backoff is fixed and simple (linear backoff, fixed max attempts)
  rather than adaptive; sufficient to demonstrate the mechanism, not tuned
  for a specific production SLA.

## Timeline note

The assessment document states the prototype should be built and improved
"over 2-3 days"; this was confirmed directly with the hiring contact before
starting, since the initial email had referenced a 24-hour window.
