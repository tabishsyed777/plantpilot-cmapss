"""FastAPI wrapper around the mock parts inventory."""

from __future__ import annotations

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from .inventory import InventoryService


class ReserveRequest(BaseModel):
    qty: int = 1


def create_inventory_app(service: InventoryService | None = None) -> FastAPI:
    app = FastAPI(title="PlantPilot Inventory API", version="0.1.0")
    svc = service or InventoryService()
    app.state.inventory = svc

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok", "service": "inventory"}

    @app.get("/parts")
    def list_parts() -> list[dict]:
        return svc.list_parts()

    @app.get("/parts/{part_id}")
    def get_part(part_id: str) -> dict:
        info = svc.check(part_id)
        if not info.get("found"):
            raise HTTPException(status_code=404, detail="unknown part")
        return info

    @app.post("/parts/{part_id}/reserve")
    def reserve(part_id: str, body: ReserveRequest) -> dict:
        result = svc.reserve(part_id, body.qty)
        if not result.get("reserved"):
            raise HTTPException(status_code=409, detail=result)
        return result

    @app.post("/parts/{part_id}/out-of-stock")
    def set_out_of_stock(part_id: str, out_of_stock: bool = True) -> dict:
        return svc.set_out_of_stock(part_id, out_of_stock)

    return app


app = create_inventory_app()
