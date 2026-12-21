"""Mock CMMS (computerised maintenance management system).

Work orders live in memory; ``snapshot``/``diff`` make the adapter grading a
plain state-diff problem: capture the CMMS state, run the agent, capture it
again, and compare the created/changed work orders with the expected outcome.
"""

from __future__ import annotations

import copy
import threading
import uuid
from datetime import datetime


class CMMSService:
    def __init__(self):
        self._orders: dict[str, dict] = {}
        self._lock = threading.Lock()

    # -- CRUD --------------------------------------------------------------
    def create_work_order(self, payload: dict) -> dict:
        with self._lock:
            work_order_id = payload.get("work_order_id") or f"WO-{uuid.uuid4().hex[:8].upper()}"
            order = {
                "work_order_id": work_order_id,
                "incident_id": payload.get("incident_id"),
                "engine_id": payload.get("engine_id"),
                "part_id": payload.get("part_id"),
                "action": payload.get("action"),
                "priority": payload.get("priority", "normal"),
                "status": payload.get("status", "open"),
                "scheduled_start": payload.get("scheduled_start"),
                "scheduled_end": payload.get("scheduled_end"),
                "crew_id": payload.get("crew_id"),
                "estimated_lost_hours": payload.get("estimated_lost_hours", 0.0),
                "estimated_cost": payload.get("estimated_cost", 0.0),
                "citations": payload.get("citations", []),
                "diagnosis": payload.get("diagnosis", {}),
                "approval": payload.get("approval", {}),
                "created_at": datetime.utcnow().isoformat(),
                "updated_at": datetime.utcnow().isoformat(),
                "history": [{"status": payload.get("status", "open"),
                             "at": datetime.utcnow().isoformat()}],
            }
            self._orders[work_order_id] = order
            return copy.deepcopy(order)

    def get(self, work_order_id: str) -> dict | None:
        with self._lock:
            order = self._orders.get(work_order_id)
            return copy.deepcopy(order) if order else None

    def list(self, status: str | None = None) -> list[dict]:
        with self._lock:
            orders = [copy.deepcopy(o) for o in self._orders.values()
                      if status is None or o["status"] == status]
        return sorted(orders, key=lambda o: o["created_at"], reverse=True)

    def update(self, work_order_id: str, patch: dict) -> dict | None:
        with self._lock:
            order = self._orders.get(work_order_id)
            if order is None:
                return None
            for key, value in patch.items():
                if key in ("work_order_id", "created_at", "history"):
                    continue
                order[key] = value
            order["updated_at"] = datetime.utcnow().isoformat()
            if "status" in patch:
                order["history"].append({"status": patch["status"],
                                         "at": order["updated_at"]})
            return copy.deepcopy(order)

    def approve(self, work_order_id: str, approver: str, comment: str = "") -> dict | None:
        return self.update(work_order_id, {
            "status": "approved",
            "approval": {"decision": "approve", "approver": approver,
                         "comment": comment, "at": datetime.utcnow().isoformat()},
        })

    def reject(self, work_order_id: str, approver: str, comment: str = "") -> dict | None:
        return self.update(work_order_id, {
            "status": "rejected",
            "approval": {"decision": "reject", "approver": approver,
                         "comment": comment, "at": datetime.utcnow().isoformat()},
        })

    # -- state diffing -----------------------------------------------------
    def snapshot(self) -> dict:
        with self._lock:
            return {"orders": copy.deepcopy(self._orders), "count": len(self._orders)}

    @staticmethod
    def diff(before: dict, after: dict) -> dict:
        """Return created / updated / removed work orders between snapshots."""
        b = before.get("orders", {})
        a = after.get("orders", {})
        created = {k: a[k] for k in a.keys() - b.keys()}
        removed = {k: b[k] for k in b.keys() - a.keys()}
        updated = {}
        for key in a.keys() & b.keys():
            changed = {
                field: {"before": b[key].get(field), "after": a[key].get(field)}
                for field in a[key]
                if a[key].get(field) != b[key].get(field) and field != "history"
            }
            if changed:
                updated[key] = changed
        return {
            "created": created,
            "updated": updated,
            "removed": removed,
            "created_count": len(created),
            "updated_count": len(updated),
            "removed_count": len(removed),
        }
