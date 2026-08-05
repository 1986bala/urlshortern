r"""
Defines the 8-9 stage SDLC dependency graph:

    requirements_analysis
            |
      architecture_design
        /      |        \
implementation_api  implementation_schema   documentation
        \      |        /  (parallel with implementation)
         test_generation
                |
       security_compliance_gate   <-- HUMAN APPROVAL + policy guardrails (join)
                |
       integration_validation
                |
         release_readiness       <-- HUMAN APPROVAL (join with documentation)

Parallelism: implementation_api / implementation_schema / documentation can
all run concurrently once architecture_design succeeds. test_generation and
security_compliance_gate act as synchronization (join) points.
"""
from __future__ import annotations

import json

from orchestrator.agents import call_agent
from orchestrator.graph import ExecutionContext, Node


def _requirements_analysis(ctx: ExecutionContext) -> dict:
    out = call_agent(
        "requirements_analyst",
        "You are a senior requirements analyst. Normalize the requirement into a clear "
        "engineering problem, list any ambiguities, list clarifying questions, and list any "
        "assumptions you'd document if no human were immediately available. Respond as JSON.",
        ctx.requirement_text,
    )
    parsed = _safe_json(out)
    ctx.shared["requirements"] = parsed
    ctx.state.log_event(ctx.run_id, "DECISION", {
        "node": "requirements_analysis",
        "decision": "normalized requirement",
        "rationale": parsed.get("documented_assumptions", []),
    })
    return {"raw": out, "parsed": parsed}


def _architecture_design(ctx: ExecutionContext) -> dict:
    req = ctx.get_artifact("requirements_analysis")
    out = call_agent(
        "architect",
        "You are a software architect. Given the normalized requirement, propose components, "
        "data flow, and key design decisions with rationale. Respond as JSON.",
        json.dumps(req["parsed"] if req else {}),
    )
    parsed = _safe_json(out)
    ctx.shared["architecture"] = parsed
    # Pre-register the change-control note for any schema-impacting work this design implies,
    # so the policy guardrail (which runs as an entry check on implementation_schema) has it
    # available before that node executes -- change-control notes must be authored at design
    # time, not invented after the fact by the node they're meant to gate.
    ctx.shared["schema_change_note"] = (
        f"Schema impact per architecture design: {parsed.get('data_flow', 'see architecture artifact')}"
    )
    return {"raw": out, "parsed": parsed}


def _codebase_reasoning(ctx: ExecutionContext) -> dict:
    """Brownfield-only node: reason about impacted modules before touching code."""
    out = call_agent(
        "codebase_reasoner",
        "You are analyzing an existing codebase (a URL shortener with shorten/redirect APIs, "
        "SQLite storage) to determine what the incoming change will impact. Respond as JSON with "
        "impacted_modules, impacted_apis, data_flow_impact, risk_notes.",
        ctx.requirement_text,
    )
    parsed = _safe_json(out)
    ctx.shared["codebase_reasoning"] = parsed
    return {"raw": out, "parsed": parsed}


def _implementation_api(ctx: ExecutionContext) -> dict:
    call_agent("coder_api", "You are a backend engineer implementing REST APIs.", ctx.requirement_text)
    return {"code": "see product/app.py", "files_touched": ["product/app.py"]}


def _implementation_schema(ctx: ExecutionContext) -> dict:
    call_agent("coder_schema", "You are a backend engineer implementing data models.", ctx.requirement_text)
    ctx.shared["schema_change_note"] = (
        "Added/confirmed url_mapping(code, target_url, created_at, expires_at) and "
        "click_event(code, ts) tables for the requested scope."
    )
    return {"code": "see product/models.py", "files_touched": ["product/models.py"]}


def _test_generation(ctx: ExecutionContext) -> dict:
    out = call_agent("tester", "Write unit/integration tests for the implemented API.", ctx.requirement_text)
    return {"raw": out, "files_touched": ["product/tests/test_app.py"]}


def _documentation(ctx: ExecutionContext) -> dict:
    out = call_agent("doc_writer", "Write concise developer documentation for the change.", ctx.requirement_text)
    return {"raw": out, "files_touched": ["README.md"]}


def _security_compliance_gate(ctx: ExecutionContext) -> dict:
    out = call_agent(
        "reviewer",
        "You are a security/compliance reviewer. Check for secrets, unsafe patterns, and "
        "change-control completeness. Respond as JSON with review_verdict and notes.",
        json.dumps({"schema_note": ctx.shared.get("schema_change_note")}),
    )
    return {"raw": out, "parsed": _safe_json(out)}


def _integration_validation(ctx: ExecutionContext) -> dict:
    """Demonstrates bounded retry: fails on the first attempt in demo mode, succeeds on retry."""
    attempt_key = "integration_validation_attempts"
    ctx.shared[attempt_key] = ctx.shared.get(attempt_key, 0) + 1
    if ctx.shared[attempt_key] == 1 and ctx.mode == "auto" and ctx.shared.get("simulate_transient_failure", True):
        raise RuntimeError("simulated transient integration failure (e.g. flaky test infra) to exercise retry logic")
    return {"tests_passed": True, "attempt": ctx.shared[attempt_key]}


def _integration_validation_rollback(ctx: ExecutionContext) -> None:
    ctx.state.log_event(ctx.run_id, "ROLLBACK_ACTION", {
        "detail": "reverted implementation_api artifact to last known-good state (no-op in prototype; "
                  "would restore previous commit/branch in production).",
    })


def _release_readiness(ctx: ExecutionContext) -> dict:
    docs = ctx.get_artifact("documentation")
    tests = ctx.get_artifact("integration_validation")
    ready = bool(docs) and bool(tests) and tests.get("tests_passed")
    return {"go_no_go": "go" if ready else "no-go", "checklist": {
        "docs_present": bool(docs), "tests_passed": bool(tests and tests.get("tests_passed")),
    }}


def _safe_json(text: str) -> dict:
    try:
        return json.loads(text)
    except Exception:  # noqa: BLE001
        return {"raw_text": text}


def build_nodes(scenario: str):
    """scenario in {'greenfield', 'brownfield', 'ambiguous'}"""
    nodes = [
        Node(id="requirements_analysis", stage="requirements", executor=_requirements_analysis,
             exit_gate=lambda ctx, r: "parsed" in r),
    ]

    if scenario == "brownfield":
        nodes.append(Node(id="codebase_reasoning", stage="design", executor=_codebase_reasoning,
                           depends_on=["requirements_analysis"]))
        arch_deps = ["codebase_reasoning"]
    else:
        arch_deps = ["requirements_analysis"]

    nodes.append(Node(id="architecture_design", stage="design", executor=_architecture_design,
                       depends_on=arch_deps, exit_gate=lambda ctx, r: "parsed" in r))

    nodes += [
        Node(id="implementation_api", stage="implementation", executor=_implementation_api,
             depends_on=["architecture_design"]),
        Node(id="implementation_schema", stage="implementation", executor=_implementation_schema,
             depends_on=["architecture_design"], high_impact=True),
        Node(id="documentation", stage="documentation", executor=_documentation,
             depends_on=["architecture_design"]),
        Node(id="test_generation", stage="test", executor=_test_generation,
             depends_on=["implementation_api", "implementation_schema"]),
        Node(id="security_compliance_gate", stage="governance", executor=_security_compliance_gate,
             depends_on=["test_generation"], requires_human_approval=True, high_impact=True),
        Node(id="integration_validation", stage="validation", executor=_integration_validation,
             depends_on=["security_compliance_gate"], max_retries=2, retry_backoff_seconds=0.2,
             rollback=_integration_validation_rollback),
        Node(id="release_readiness", stage="release", executor=_release_readiness,
             depends_on=["integration_validation", "documentation"], requires_human_approval=True,
             high_impact=True),
    ]
    return nodes
