"""Mock inventory and CMMS services (in-process logic + FastAPI apps)."""

from .cmms import CMMSService
from .cmms_api import create_cmms_app
from .inventory import InventoryService, Part, default_parts
from .inventory_api import create_inventory_app

__all__ = [
    "CMMSService",
    "InventoryService",
    "Part",
    "create_cmms_app",
    "create_inventory_app",
    "default_parts",
]
