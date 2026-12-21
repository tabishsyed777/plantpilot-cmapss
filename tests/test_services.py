from plantpilot.services import CMMSService, InventoryService


def test_inventory_reserve_and_out_of_stock():
    inventory = InventoryService()
    info = inventory.check("HPC_BLADE_SET")
    assert info["found"] and info["in_stock"]
    assert info["alternate_in_stock"]

    reserved = inventory.reserve("HPC_BLADE_SET")
    assert reserved["reserved"]
    assert inventory.check("HPC_BLADE_SET")["stock"] == info["stock"] - 1

    inventory.set_out_of_stock("HPC_BLADE_SET")
    after = inventory.check("HPC_BLADE_SET")
    assert not after["in_stock"]
    assert not inventory.reserve("HPC_BLADE_SET")["reserved"]

    assert inventory.check("DOES_NOT_EXIST")["found"] is False


def test_cmms_lifecycle_and_diff():
    cmms = CMMSService()
    before = cmms.snapshot()
    order = cmms.create_work_order({
        "incident_id": "INC-1", "engine_id": 3, "part_id": "FAN_BEARING",
        "action": "replace_part", "status": "pending_approval",
    })
    assert order["work_order_id"].startswith("WO-")
    assert len(cmms.list()) == 1

    approved = cmms.approve(order["work_order_id"], "inspector", "ok")
    assert approved["status"] == "approved"
    assert approved["approval"]["approver"] == "inspector"

    after = cmms.snapshot()
    diff = CMMSService.diff(before, after)
    assert diff["created_count"] == 1
    assert diff["updated_count"] == 0
    assert diff["created"][order["work_order_id"]]["status"] == "approved"


def test_cmms_diff_detects_updates():
    cmms = CMMSService()
    order = cmms.create_work_order({"engine_id": 1, "action": "inspect_engine"})
    before = cmms.snapshot()
    cmms.update(order["work_order_id"], {"priority": "AOG"})
    diff = CMMSService.diff(before, cmms.snapshot())
    assert diff["updated_count"] == 1
    assert diff["updated"][order["work_order_id"]]["priority"]["after"] == "AOG"
