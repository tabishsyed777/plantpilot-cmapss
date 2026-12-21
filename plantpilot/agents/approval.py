"""Human approval gate: decision model and an auto-approval policy for eval."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class ApprovalDecision:
    decision: str                     # approve | edit | reject
    approver: str = "auto-policy"
    comment: str = ""
    edits: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {
            "decision": self.decision,
            "approver": self.approver,
            "comment": self.comment,
            "edits": self.edits,
        }


def auto_decision(interrupt_payload: dict, approve: bool = True,
                  approver: str = "auto-policy") -> dict:
    """Deterministic stand-in for the human during evaluation.

    Approves only when the recommendation passed policy and carries citations;
    otherwise rejects with the reason.  This keeps the interrupt/resume path
    exercised while making eval reproducible.
    """
    policy = interrupt_payload.get("policy", {})
    recommendation = interrupt_payload.get("work_order", {})
    citations = recommendation.get("citations") or []
    if not approve:
        return ApprovalDecision(
            "reject", approver, "rejected by auto policy (requested)"
        ).as_dict()
    if not policy.get("allowed", False):
        return ApprovalDecision(
            "reject", approver, "rejected: policy did not allow the recommendation"
        ).as_dict()
    if not citations:
        return ApprovalDecision(
            "reject", approver, "rejected: no procedure citation"
        ).as_dict()
    return ApprovalDecision(
        "approve", approver, "auto-approved: policy pass with citations"
    ).as_dict()
