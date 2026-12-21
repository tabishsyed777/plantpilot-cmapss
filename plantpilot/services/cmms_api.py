"""FastAPI wrapper around the mock CMMS."""

from __future__ import annotations

from fastapi import Body, FastAPI, HTTPException
from pydantic import BaseModel

from .cmms import CMMSService


class ApprovalRequest(BaseModel):
    approver: str = "inspector"
    comment: str = ""


def create_cmms_app(service: CMMSService | None = None) -> FastAPI:
    app = FastAPI(title="PlantPilot CMMS API", version="0.1.0")
    svc = service or CMMSService()
    app.state.cmms = svc

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok", "service": "cmms"}

    @app.get("/work-orders")
    def list_work_orders(status: str | None = None) -> list[dict]:
        return svc.list(status)

    @app.get("/work-orders/{work_order_id}")
    def get_work_order(work_order_id: str) -> dict:
        order = svc.get(work_order_id)
        if order is None:
            raise HTTPException(status_code=404, detail="work order not found")
        return order

    @app.post("/work-orders")
    def create_work_order(payload: dict = Body(...)) -> dict:
        return svc.create_work_order(payload)

    @app.patch("/work-orders/{work_order_id}")
    def update_work_order(work_order_id: str, patch: dict = Body(...)) -> dict:
        order = svc.update(work_order_id, patch)
        if order is None:
            raise HTTPException(status_code=404, detail="work order not found")
        return order

    @app.post("/work-orders/{work_order_id}/approve")
    def approve(work_order_id: str, body: ApprovalRequest) -> dict:
        order = svc.approve(work_order_id, body.approver, body.comment)
        if order is None:
            raise HTTPException(status_code=404, detail="work order not found")
        return order

    @app.post("/work-orders/{work_order_id}/reject")
    def reject(work_order_id: str, body: ApprovalRequest) -> dict:
        order = svc.reject(work_order_id, body.approver, body.comment)
        if order is None:
            raise HTTPException(status_code=404, detail="work order not found")
        return order

    @app.get("/state")
    def state() -> dict:
        return svc.snapshot()

    return app


app = create_cmms_app()
