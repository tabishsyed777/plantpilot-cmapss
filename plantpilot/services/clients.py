"""HTTP clients for running the agents against the FastAPI mock services.

The in-process services are the default for evaluation (fast and reliable);
these clients are used with ``--http`` when the APIs are running via
``make serve``.  They mirror the subset of the service interface the agents use.
"""

from __future__ import annotations

import httpx


class InventoryClient:
    def __init__(self, base_url: str = "http://127.0.0.1:8010", timeout: float = 10.0):
        self._client = httpx.Client(base_url=base_url, timeout=timeout)

    def check(self, part_id: str) -> dict:
        response = self._client.get(f"/parts/{part_id}")
        if response.status_code == 404:
            return {"part_id": part_id, "found": False, "in_stock": False, "stock": 0,
                    "lead_time_days": 0, "alternate": None, "alternate_in_stock": False}
        response.raise_for_status()
        return response.json()

    def reserve(self, part_id: str, qty: int = 1) -> dict:
        response = self._client.post(f"/parts/{part_id}/reserve", json={"qty": qty})
        if response.status_code == 409:
            return response.json()["detail"]
        response.raise_for_status()
        return response.json()

    def list_parts(self) -> list[dict]:
        response = self._client.get("/parts")
        response.raise_for_status()
        return response.json()

    def set_out_of_stock(self, part_id: str, out_of_stock: bool = True) -> dict:
        response = self._client.post(
            f"/parts/{part_id}/out-of-stock", params={"out_of_stock": out_of_stock}
        )
        response.raise_for_status()
        return response.json()


class CMMSClient:
    def __init__(self, base_url: str = "http://127.0.0.1:8011", timeout: float = 10.0):
        self._client = httpx.Client(base_url=base_url, timeout=timeout)

    def create_work_order(self, payload: dict) -> dict:
        response = self._client.post("/work-orders", json=payload)
        response.raise_for_status()
        return response.json()

    def get(self, work_order_id: str) -> dict | None:
        response = self._client.get(f"/work-orders/{work_order_id}")
        if response.status_code == 404:
            return None
        response.raise_for_status()
        return response.json()

    def list(self, status: str | None = None) -> list[dict]:
        params = {"status": status} if status else {}
        response = self._client.get("/work-orders", params=params)
        response.raise_for_status()
        return response.json()

    def update(self, work_order_id: str, patch: dict) -> dict | None:
        response = self._client.patch(f"/work-orders/{work_order_id}", json=patch)
        if response.status_code == 404:
            return None
        response.raise_for_status()
        return response.json()

    def snapshot(self) -> dict:
        response = self._client.get("/state")
        response.raise_for_status()
        return response.json()
