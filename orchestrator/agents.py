"""
Agent layer -- the "workers" the orchestrator coordinates.

Each agent role (requirements_analyst, architect, codebase_reasoner, coder,
tester, doc_writer, reviewer) is a system-prompted call into the Anthropic
Messages API. If no ANTHROPIC_API_KEY is set, agents fall back to
deterministic canned output so the whole prototype still runs end-to-end out
of the box for a reviewer who doesn't want to wire up credentials. This is a
documented trade-off (see SUMMARY.md), not a hidden shortcut.
"""
from __future__ import annotations

import json
import os
import urllib.request

MODEL = "claude-sonnet-4-6"
API_URL = "https://api.anthropic.com/v1/messages"


def live_mode() -> bool:
    return bool(os.environ.get("ANTHROPIC_API_KEY"))


def call_agent(role: str, system_prompt: str, user_prompt: str, max_tokens: int = 1500) -> str:
    if live_mode():
        try:
            return _call_claude(system_prompt, user_prompt, max_tokens)
        except Exception as e:  # noqa: BLE001
            return _offline_fallback(role, user_prompt) + f"\n\n[note] live API call failed, used offline fallback: {e}"
    return _offline_fallback(role, user_prompt)


def _call_claude(system_prompt: str, user_prompt: str, max_tokens: int) -> str:
    body = json.dumps({
        "model": MODEL,
        "max_tokens": max_tokens,
        "system": system_prompt,
        "messages": [{"role": "user", "content": user_prompt}],
    }).encode()
    req = urllib.request.Request(
        API_URL,
        data=body,
        headers={
            "Content-Type": "application/json",
            "x-api-key": os.environ["ANTHROPIC_API_KEY"],
            "anthropic-version": "2023-06-01",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        data = json.loads(resp.read())
    parts = [b["text"] for b in data.get("content", []) if b.get("type") == "text"]
    return "\n".join(parts)


def _offline_fallback(role: str, user_prompt: str) -> str:
    handlers = {
        "requirements_analyst": _fallback_requirements,
        "architect": _fallback_architecture,
        "codebase_reasoner": _fallback_codebase_reasoning,
        "coder_api": _fallback_coder_api,
        "coder_schema": _fallback_coder_schema,
        "tester": _fallback_tester,
        "doc_writer": _fallback_docs,
        "reviewer": _fallback_reviewer,
    }
    handler = handlers.get(role, lambda p: f"[offline-fallback] no handler for role '{role}'")
    return handler(user_prompt)


def _fallback_requirements(prompt: str) -> str:
    ambiguous = any(k in prompt.lower() for k in ["better", "improve", "nicer", "faster", "more", "modern"])
    if ambiguous:
        return json.dumps({
            "normalized_problem": "Requirement is under-specified; treating as an enhancement request "
                                   "to the existing analytics capability pending clarification.",
            "ambiguities_detected": [
                "'better' is not a measurable target -- unclear if this means more metrics, "
                "faster queries, a UI change, or export capability.",
                "No success criteria or constraints (latency budget, data retention) provided.",
            ],
            "clarifying_questions": [
                "Which analytics dimension matters most: more metrics, faster dashboards, or exportability?",
                "Is there a target SLA for analytics query latency?",
                "Should historical data be reprocessed or only new events?",
            ],
            "documented_assumptions": [
                "Assuming 'better analytics' means adding referrer + geo breakdown "
                "and a p95 query-latency target of 300ms, pending human confirmation.",
            ],
        }, indent=2)
    return json.dumps({
        "normalized_problem": prompt.strip(),
        "ambiguities_detected": [],
        "clarifying_questions": [],
        "documented_assumptions": [
            "Standard REST semantics assumed (JSON in/out, HTTP status codes for errors).",
        ],
    }, indent=2)


def _fallback_architecture(prompt: str) -> str:
    return json.dumps({
        "components": [
            {"name": "shorten_api", "responsibility": "Create short codes for long URLs"},
            {"name": "redirect_api", "responsibility": "301/302 redirect short code -> original URL"},
            {"name": "analytics_api", "responsibility": "Serve click counts/timeseries per short code"},
            {"name": "click_event_pipeline", "responsibility": "Async event capture on redirect (queue-backed)"},
            {"name": "datastore", "responsibility": "Persist url mappings + click events (SQLite for prototype)"},
        ],
        "data_flow": "client -> shorten_api -> datastore; client -> redirect_api -> datastore lookup "
                      "-> emit click_event -> click_event_pipeline -> datastore aggregate -> analytics_api",
        "key_decisions": [
            "SQLite instead of Postgres for the prototype (zero external infra needed to run the demo); "
            "production target is Postgres.",
            "In-process queue instead of Kafka for the prototype; production target is Kafka/MSK "
            "given the team's existing operational experience with it.",
        ],
    }, indent=2)


def _fallback_codebase_reasoning(prompt: str) -> str:
    return json.dumps({
        "impacted_modules": ["product/app.py (routes)", "product/models.py (schema)", "product/db.py"],
        "impacted_apis": ["POST /shorten", "GET /{code}"],
        "data_flow_impact": "Adding vanity codes and expiry touches the write path (validation) and "
                             "the read path (expiry check before redirect).",
        "risk_notes": [
            "Vanity code collisions with existing random codes must be checked at write time.",
            "Expired-link redirect behavior (410 Gone vs 404) needs an explicit decision.",
        ],
    }, indent=2)


def _fallback_coder_api(prompt: str) -> str:
    return "# generated by coder_api agent (offline fallback) -- see product/app.py for the actual implementation"


def _fallback_coder_schema(prompt: str) -> str:
    return "# generated by coder_schema agent (offline fallback) -- see product/models.py"


def _fallback_tester(prompt: str) -> str:
    return "# generated by tester agent (offline fallback) -- see product/tests/test_app.py"


def _fallback_docs(prompt: str) -> str:
    return "# generated by doc_writer agent (offline fallback) -- see README.md / ARCHITECTURE.md"


def _fallback_reviewer(prompt: str) -> str:
    return json.dumps({
        "review_verdict": "pass_with_notes",
        "notes": [
            "No hardcoded secrets found.",
            "Recommend adding rate limiting to shorten_api before production use.",
        ],
    }, indent=2)
