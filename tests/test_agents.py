from plantpilot import config
from plantpilot.agents import AgentTools, IncidentGraph
from plantpilot.services import CMMSService, InventoryService
from plantpilot.store import Store


def make_incident(cmapss, engine_id: int = 19) -> dict:
    frame = cmapss.train[cmapss.train["unit"] == engine_id].tail(30)
    return {
        "incident_id": f"INC-TEST-{engine_id}",
        "engine_id": engine_id,
        "cycle": int(frame["cycle"].max()),
        "severity": "warning",
        "rul_pred": 35.0,
        "drifted_sensors": ["s3", "s7", "s11"],
        "anomaly_score": 0.9,
        "window": frame[["cycle"] + config.SENSOR_COLS].to_dict("records"),
    }


def make_graph(kb, inventory=None, store=None):
    tools = AgentTools(
        kb=kb,
        inventory=inventory or InventoryService(),
        cmms=CMMSService(),
        store=store,
    )
    return IncidentGraph(tools), tools


def test_full_graph_with_human_gate(cmapss, kb):
    store = Store(":memory:")
    graph, _ = make_graph(kb, store=store)
    incident = make_incident(cmapss)

    pending = graph.run(incident, auto_approve=None)
    assert pending["status"] == "pending_approval"
    payload = pending["interrupt"]
    assert payload["policy"]["allowed"]
    assert payload["policy"]["requires_approval"]
    assert payload["work_order"]["citations"]

    # every claim cites a chunk that was actually retrieved
    retrieved = {chunk["chunk_id"] for chunk in pending["state"]["retrieved"]}
    claimed = [cid for claim in pending["state"]["claims"] for cid in claim["citations"]]
    assert claimed and set(claimed) <= retrieved

    done = graph.resume(pending["thread_id"],
                        {"decision": "approve", "approver": "pytest", "comment": "ok"})
    assert done["status"] == "completed"
    work_order = done["state"]["work_order"]
    assert work_order["work_order_id"].startswith("WO-")
    assert work_order["status"] == "approved"
    assert work_order["approval"]["approver"] == "pytest"
    assert store.count("agent_events") >= 6


def test_rejection_path(cmapss, kb):
    graph, _ = make_graph(kb)
    pending = graph.run(make_incident(cmapss), auto_approve=None)
    done = graph.resume(pending["thread_id"],
                        {"decision": "reject", "approver": "pytest", "comment": "no"})
    assert done["status"] == "completed"
    assert not (done["state"].get("work_order") or {}).get("work_order_id")


def test_out_of_stock_falls_back_to_inspection(cmapss, kb):
    inventory = InventoryService(out_of_stock=["HPC_BLADE_SET", "HPC_BLADE_SET_REFURB"])
    graph, _ = make_graph(kb, inventory=inventory)
    pending = graph.run(make_incident(cmapss), auto_approve=None)
    payload = pending["interrupt"]
    assert payload["work_order"]["action"] == "inspect_engine"
    assert payload["policy"]["allowed"]
