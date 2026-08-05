"""
Policy guardrails: security / compliance / change-control checks applied to
high-impact nodes before they're allowed to execute.

Intentionally a simple, extensible rule engine rather than a full
static-analysis tool -- the point for this assessment is to demonstrate
*where* and *how* guardrails are enforced in the orchestration lifecycle.
"""
from __future__ import annotations

import re

SECRET_PATTERNS = [
    re.compile(r"(?i)api[_-]?key\s*=\s*['\"][a-z0-9]{16,}['\"]"),
    re.compile(r"(?i)password\s*=\s*['\"].+['\"]"),
    re.compile(r"AKIA[0-9A-Z]{16}"),
]

DISALLOWED_PATTERNS = [
    (re.compile(r"eval\("), "use of eval() is disallowed"),
    (re.compile(r"(?i)DROP\s+TABLE"), "raw DROP TABLE statement detected"),
]


def scan_text_for_secrets(text: str):
    findings = []
    for pattern in SECRET_PATTERNS:
        if pattern.search(text):
            findings.append(f"possible hardcoded secret matching /{pattern.pattern}/")
    for pattern, message in DISALLOWED_PATTERNS:
        if pattern.search(text):
            findings.append(message)
    return findings


class PolicyGate:
    def __init__(self, rules=None):
        self.rules = rules or [self._rule_no_secrets_in_artifacts, self._rule_schema_change_requires_note]

    def _rule_no_secrets_in_artifacts(self, node, ctx):
        violations = []
        for node_id, artifact in ctx.artifacts.items():
            code = artifact.get("code") if isinstance(artifact, dict) else None
            if code:
                for finding in scan_text_for_secrets(code):
                    violations.append(f"[{node_id}] {finding}")
        return violations

    def _rule_schema_change_requires_note(self, node, ctx):
        if node.id == "implementation_schema":
            note = ctx.shared.get("schema_change_note")
            if not note:
                return ["schema-impacting node missing a documented change note (change-control requirement)"]
        return []

    def check(self, node, ctx) -> bool:
        all_violations = []
        for rule in self.rules:
            all_violations.extend(rule(node, ctx))
        if all_violations:
            ctx.state.log_event(ctx.run_id, "POLICY_VIOLATIONS", {"node": node.id, "violations": all_violations})
            return False
        ctx.state.log_event(ctx.run_id, "POLICY_CHECK_PASSED", {"node": node.id})
        return True
