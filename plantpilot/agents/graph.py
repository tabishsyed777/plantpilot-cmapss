"""LangGraph assembly of the incident-handling workflow.

    monitor -> diagnosis -> parts -> planner -> safety
                                                 |-- blocked --> END
                                                 |-- approval gate (interrupt)
                                                 |        |-- approve/edit --> action
                                                 |        |-- reject -------> rejected
                                                 |-- no approval needed --> action

The approval gate is a real LangGraph ``interrupt``: the graph is checkpointed,
the caller can inspect the pending work order, and execution resumes with a
human decision (``Command(resume=...)``) or with the deterministic auto policy
used during evaluation.
"""

from __future__ import annotations

from dataclasses import asdict, is_dataclass

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command

from .approval import auto_decision
from .nodes import (
    make_action_node,
    make_approval_node,
    make_diagnosis_node,
    make_monitor_node,
    make_parts_node,
    make_planner_node,
    make_rejected_node,
    make_safety_node,
)
from .state import IncidentState
from .tools import AgentTools


def initial_state(incident) -> dict:
    data = asdict(incident) if is_dataclass(incident) else dict(incident)
    window = data.pop("window", None)
    if window is None:
        window = data.pop("sensor_window", [])
    else:
        data.pop("sensor_window", None)
    return {
        "incident_id": data["incident_id"],
        "engine_id": int(data["engine_id"]),
        "cycle": int(data["cycle"]),
        "severity": data.get("severity", "warning"),
        "rul_pred": float(data.get("rul_pred", 0.0)),
        "sensor_window": window,
        "drifted_sensors": list(data.get("drifted_sensors") or []),
        "anomaly_score": float(data.get("anomaly_score") or 0.0),
        "events": [],
        "errors": [],
    }


def route_after_safety(state: IncidentState) -> str:
    policy = state.get("policy") or {}
    if not policy.get("allowed"):
        return "end"
    if policy.get("requires_approval"):
        return "approval"
    return "action"


def route_after_approval(state: IncidentState) -> str:
    decision = (state.get("approval") or {}).get("decision")
    return "action" if decision in ("approve", "edit") else "rejected"


class IncidentGraph:
    def __init__(self, tools: AgentTools):
        self.tools = tools
        builder = StateGraph(IncidentState)
        builder.add_node("monitor", make_monitor_node(tools))
        builder.add_node("diagnosis", make_diagnosis_node(tools))
        builder.add_node("parts", make_parts_node(tools))
        builder.add_node("planner", make_planner_node(tools))
        builder.add_node("safety", make_safety_node(tools))
        builder.add_node("approval", make_approval_node(tools))
        builder.add_node("action", make_action_node(tools))
        builder.add_node("rejected", make_rejected_node(tools))

        builder.add_edge(START, "monitor")
        builder.add_edge("monitor", "diagnosis")
        builder.add_edge("diagnosis", "parts")
        builder.add_edge("parts", "planner")
        builder.add_edge("planner", "safety")
        builder.add_conditional_edges(
            "safety", route_after_safety,
            {"approval": "approval", "action": "action", "end": END},
        )
        builder.add_conditional_edges(
            "approval", route_after_approval,
            {"action": "action", "rejected": "rejected"},
        )
        builder.add_edge("action", END)
        builder.add_edge("rejected", END)
        self.checkpointer = MemorySaver()
        self.graph = builder.compile(checkpointer=self.checkpointer)

    # -- execution helpers -------------------------------------------------
    @staticmethod
    def _config(thread_id: str) -> dict:
        return {"configurable": {"thread_id": thread_id}}

    def _package(self, thread_id: str, result: dict, cfg: dict) -> dict:
        state = self.graph.get_state(cfg).values
        if "__interrupt__" in result:
            interrupts = result["__interrupt__"]
            payload = interrupts[0].value if interrupts and hasattr(interrupts[0], "value") else None
            return {"thread_id": thread_id, "status": "pending_approval",
                    "interrupt": payload, "state": state}
        return {"thread_id": thread_id, "status": "completed", "state": state}

    def start(self, incident, thread_id: str | None = None) -> dict:
        if thread_id is None:
            import uuid

            incident_id = (incident["incident_id"] if isinstance(incident, dict)
                           else incident.incident_id)
            # unique per run: the same incident may be handled repeatedly
            thread_id = f"thread-{incident_id}-{uuid.uuid4().hex[:6]}"
        cfg = self._config(thread_id)
        result = self.graph.invoke(initial_state(incident), cfg)
        return self._package(thread_id, result, cfg)

    def resume(self, thread_id: str, decision) -> dict:
        cfg = self._config(thread_id)
        if hasattr(decision, "as_dict"):
            decision = decision.as_dict()
        result = self.graph.invoke(Command(resume=decision), cfg)
        return self._package(thread_id, result, cfg)

    def run(self, incident, auto_approve: bool | None = True,
            thread_id: str | None = None, approver: str = "auto-policy") -> dict:
        """Run to completion, through the approval gate.

        ``auto_approve=True`` resumes the interrupt with the deterministic auto
        policy; ``None`` returns the pending state for a human to decide.
        """
        out = self.start(incident, thread_id)
        if out["status"] == "pending_approval":
            if auto_approve is None:
                return out
            decision = auto_decision(out.get("interrupt") or {},
                                     approve=bool(auto_approve), approver=approver)
            out = self.resume(out["thread_id"], decision)
        return out
