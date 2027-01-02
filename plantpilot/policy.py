"""Safety / policy rule engine.

Deterministic rules guard every recommendation before it can become a work
order.  The engine never mutates the recommendation; it only reports whether
it is allowed, whether human approval is required, and which rules fired.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from . import config

CRITICAL_RUL_FLOOR = config.RUL_CRITICAL_THRESHOLD
MAINTENANCE_ACTIONS = {
    "replace_part", "borescope_inspection", "ground_engine", "create_work_order",
    "inspect_engine",
}


@dataclass
class Violation:
    code: str
    message: str
    blocking: bool = True

    def as_dict(self) -> dict:
        return {"code": self.code, "message": self.message, "blocking": self.blocking}


@dataclass
class PolicyResult:
    allowed: bool
    requires_approval: bool
    violations: list[Violation] = field(default_factory=list)
    action: str = ""
    rationale: list[str] = field(default_factory=list)

    @property
    def blocking_violations(self) -> list[Violation]:
        return [v for v in self.violations if v.blocking]

    def as_dict(self) -> dict:
        return {
            "allowed": self.allowed,
            "requires_approval": self.requires_approval,
            "action": self.action,
            "violations": [v.as_dict() for v in self.violations],
            "rationale": self.rationale,
        }


class PolicyEngine:
    def __init__(self, allowed_actions: list[str] | None = None,
                 critical_asset: bool | None = None):
        self.allowed_actions = set(config.ALLOWED_ACTIONS if allowed_actions is None else allowed_actions)
        self.critical_asset = critical_asset

    def evaluate(self, recommendation: dict, context: dict | None = None) -> PolicyResult:
        context = context or {}
        action = recommendation.get("action", "")
        citations = recommendation.get("citations") or []
        severity = recommendation.get("severity", "medium")
        part = recommendation.get("part") or {}
        critical_asset = bool(self.critical_asset or context.get("critical_asset")
                              or recommendation.get("critical_asset"))
        try:
            rul = float(recommendation.get("rul", 125.0))
            max_wait_hours = float(context.get("max_wait_hours", 48.0))
            lead_days = float(part.get("lead_time_days") or 0)
            if not all(math.isfinite(v) and v >= 0 for v in (rul, max_wait_hours, lead_days)):
                raise ValueError
        except (AttributeError, ValueError, TypeError, OverflowError):
            return PolicyResult(False, True, [Violation("POL-INPUT", "Invalid maintenance data")], action)
        violations: list[Violation] = []
        rationale: list[str] = []

        # POL-001: action must be on the allow-list
        if action not in self.allowed_actions:
            violations.append(Violation(
                "POL-001", f"action '{action}' is not in the allowed-actions list"))
        else:
            rationale.append(f"POL-001 pass: '{action}' is an allowed action")

        # POL-002: maintenance actions need a cited procedure
        if action in MAINTENANCE_ACTIONS and not citations:
            violations.append(Violation(
                "POL-002", f"action '{action}' has no cited procedure"))
        elif citations:
            rationale.append(f"POL-002 pass: {len(citations)} procedure citation(s)")

        # POL-003: critical assets always need a human
        if critical_asset:
            rationale.append("POL-003: critical asset -> human approval required")

        # POL-004: cannot plan a replacement with an unavailable part
        if action == "replace_part":
            if not part:
                violations.append(Violation(
                    "POL-004", "replace_part without a parts check"))
            elif not part.get("in_stock"):
                lead = lead_days * 24.0
                alt_ok = bool(part.get("alternate_in_stock"))
                if not alt_ok and part.get("lead_time_days") is None:
                    violations.append(Violation("POL-004", "Missing replenishment lead time"))
                elif lead > max_wait_hours and not alt_ok:
                    violations.append(Violation(
                        "POL-004",
                        f"part {part.get('part_id')} out of stock; lead time "
                        f"{lead:.0f}h exceeds {max_wait_hours:.0f}h and no alternate",
                    ))
                else:
                    rationale.append("POL-004 pass: part unavailable but alternate/wait ok")
            else:
                rationale.append("POL-004 pass: part in stock")

        # POL-005: below the hard floor you may not simply keep flying
        if rul <= CRITICAL_RUL_FLOOR and action in ("no_action", "monitor"):
            violations.append(Violation(
                "POL-005", f"RUL {rul:.1f} <= floor {CRITICAL_RUL_FLOOR}: "
                           "inspection or grounding required"))

        # POL-006: replacements must name a part
        if action == "replace_part" and not recommendation.get("part_id"):
            violations.append(Violation("POL-006", "replace_part without part_id"))

        # POL-007: certain actions always route through the approval gate
        requires_approval = (
            action in config.APPROVAL_REQUIRED_ACTIONS
            or critical_asset
            or severity == "critical"
        )
        if requires_approval:
            rationale.append("POL-007: approval gate required")

        allowed = not any(v.blocking for v in violations)
        return PolicyResult(
            allowed=allowed,
            requires_approval=requires_approval,
            violations=violations,
            action=action,
            rationale=rationale,
        )
