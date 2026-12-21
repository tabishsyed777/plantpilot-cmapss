"""Toolbelt shared by the agent nodes, with retry and fault-injection hooks."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from ..injection import FaultInjector, retry
from ..planner import MaintenanceJob, PlanResult, plan_maintenance
from ..policy import PolicyEngine, PolicyResult
from ..rag import KnowledgeBase
from ..services import CMMSService, InventoryService
from ..store import Store


@dataclass
class AgentTools:
    kb: KnowledgeBase
    inventory: InventoryService
    cmms: CMMSService
    store: Store | None = None
    policy: PolicyEngine = field(default_factory=PolicyEngine)
    injector: FaultInjector | None = None
    run_id: str = "run"

    # -- generic call with injection + retry ------------------------------
    def _call(self, name: str, fn: Callable[[], Any]) -> tuple[Any, str | None]:
        target = self.injector.wrap_tool(fn, name) if self.injector else fn
        return retry(target, attempts=4, base_delay=0.01)

    # -- knowledge base ----------------------------------------------------
    def retrieve(self, query: str, k: int = 4) -> tuple[list[dict], str | None]:
        results, error = self._call("kb.search", lambda: self.kb.search(query, k=k))
        out = []
        for result in results or []:
            item = result.as_dict()
            item["text"] = result.text
            out.append(item)
        return out, error

    # -- inventory ---------------------------------------------------------
    def check_part(self, part_id: str) -> tuple[dict | None, str | None]:
        return self._call("inventory.check", lambda: self.inventory.check(part_id))

    # -- planner -----------------------------------------------------------
    def plan(self, jobs: list[MaintenanceJob], horizon_hours: int = 72,
             crews: int = 2) -> tuple[PlanResult | None, str | None]:
        return self._call(
            "planner.plan",
            lambda: plan_maintenance(jobs, horizon_hours=horizon_hours, crews=crews),
        )

    # -- policy ------------------------------------------------------------
    def evaluate_policy(self, recommendation: dict, context: dict) -> PolicyResult:
        return self.policy.evaluate(recommendation, context)

    # -- CMMS --------------------------------------------------------------
    def create_cmms_work_order(self, payload: dict) -> tuple[dict | None, str | None]:
        return self._call("cmms.create_work_order",
                          lambda: self.cmms.create_work_order(payload))

    # -- observability -----------------------------------------------------
    def log(self, incident_id: str, agent: str, status: str, summary: str,
            payload: dict | None = None) -> None:
        if self.store is not None:
            self.store.log_event(incident_id, agent, status, summary, payload or {})
