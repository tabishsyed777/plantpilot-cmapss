"""Mock parts inventory.

The agent talks to this through :mod:`plantpilot.services.inventory_api` when
running in HTTP mode, or calls the same methods in-process for fast, reliable
evaluation.  Fault injection can force any part out of stock.
"""

from __future__ import annotations

import threading
from dataclasses import asdict, dataclass


@dataclass
class Part:
    part_id: str
    name: str
    stock: int
    lead_time_days: int
    unit_cost: float
    alternate: str | None = None


def default_parts() -> list[Part]:
    return [
        Part("HPC_BLADE_SET", "HPC blade set", stock=2, lead_time_days=21,
             unit_cost=185_000.0, alternate="HPC_BLADE_SET_REFURB"),
        Part("HPC_BLADE_SET_REFURB", "HPC blade set (refurbished)", stock=1,
             lead_time_days=7, unit_cost=95_000.0),
        Part("FAN_BEARING", "Fan bearing assembly", stock=3, lead_time_days=10,
             unit_cost=42_000.0),
        Part("LUBE_PUMP", "Main lube pump", stock=2, lead_time_days=5,
             unit_cost=18_500.0),
        Part("COMBUSTOR_LINER", "Combustor liner", stock=1, lead_time_days=30,
             unit_cost=76_000.0),
        Part("HPT_SEAL", "HPT interstage seal", stock=4, lead_time_days=12,
             unit_cost=23_000.0),
        Part("BLEED_VALVE", "Bleed valve actuator", stock=5, lead_time_days=4,
             unit_cost=9_500.0),
        Part("VSV_ACTUATOR", "VSV actuator", stock=1, lead_time_days=18,
             unit_cost=31_000.0),
    ]


class InventoryService:
    def __init__(self, parts: list[Part] | None = None,
                 out_of_stock: list[str] | None = None):
        self._parts = {p.part_id: p for p in (parts or default_parts())}
        self._lock = threading.Lock()
        for part_id in out_of_stock or []:
            if part_id in self._parts:
                self._parts[part_id].stock = 0

    def list_parts(self) -> list[dict]:
        with self._lock:
            return [asdict(p) for p in self._parts.values()]

    def get(self, part_id: str) -> Part | None:
        return self._parts.get(part_id)

    def check(self, part_id: str) -> dict:
        with self._lock:
            part = self._parts.get(part_id)
            if part is None:
                return {"part_id": part_id, "found": False, "in_stock": False,
                        "stock": 0, "lead_time_days": 0, "alternate": None,
                        "alternate_in_stock": False}
            alternate = self._parts.get(part.alternate) if part.alternate else None
            return {
                "part_id": part.part_id,
                "name": part.name,
                "found": True,
                "in_stock": part.stock > 0,
                "stock": part.stock,
                "lead_time_days": part.lead_time_days,
                "unit_cost": part.unit_cost,
                "alternate": part.alternate,
                "alternate_in_stock": bool(alternate and alternate.stock > 0),
                "alternate_lead_time_days": alternate.lead_time_days if alternate else None,
            }

    def reserve(self, part_id: str, qty: int = 1) -> dict:
        with self._lock:
            part = self._parts.get(part_id)
            if part is None:
                return {"reserved": False, "reason": "unknown_part", "part_id": part_id}
            if part.stock < qty:
                return {"reserved": False, "reason": "out_of_stock",
                        "part_id": part_id, "stock": part.stock}
            part.stock -= qty
            return {"reserved": True, "part_id": part_id, "remaining": part.stock}

    def set_out_of_stock(self, part_id: str, out_of_stock: bool = True) -> dict:
        with self._lock:
            part = self._parts.get(part_id)
            if part is None:
                return {"ok": False, "reason": "unknown_part"}
            part.stock = 0 if out_of_stock else max(part.stock, 1)
            return {"ok": True, "part_id": part_id, "stock": part.stock}
