"""Central configuration: paths, dataset columns, thresholds and the cost model.

Every number that is an *assumption* (costs, thresholds) lives here so the
evaluation can state it explicitly instead of hiding it in code.
"""

from __future__ import annotations

from pathlib import Path

# --------------------------------------------------------------------------
# Paths
# --------------------------------------------------------------------------
PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = PROJECT_ROOT / "data"
RAW_DIR = DATA_DIR / "raw"
ARTIFACTS_DIR = PROJECT_ROOT / "artifacts"
KB_DIR = PROJECT_ROOT / "docs" / "kb"

RUL_MODEL_PATH = ARTIFACTS_DIR / "rul_model.joblib"
DRIFT_MODEL_PATH = ARTIFACTS_DIR / "drift_model.joblib"
RAG_DIR = ARTIFACTS_DIR / "rag"
EVAL_REPORT_PATH = ARTIFACTS_DIR / "eval_report.json"
EVAL_REPORT_MD_PATH = ARTIFACTS_DIR / "eval_report.md"
DB_PATH = ARTIFACTS_DIR / "plantpilot.duckdb"

SUBSET = "FD001"

# --------------------------------------------------------------------------
# C-MAPSS schema
# --------------------------------------------------------------------------
SETTING_COLS = ["setting_1", "setting_2", "setting_3"]
SENSOR_COLS = [f"s{i}" for i in range(1, 22)]
COLUMNS = ["unit", "cycle"] + SETTING_COLS + SENSOR_COLS

# --------------------------------------------------------------------------
# Modelling
# --------------------------------------------------------------------------
RUL_CAP = 125            # piecewise-linear target cap (common C-MAPSS practice)
FEATURE_WINDOW = 80      # rolling window for mean/std features (chosen on held-out engines)
HOLDOUT_FRACTION = 0.25   # engines held out for run-to-failure evaluation
SEED = 42

# --------------------------------------------------------------------------
# Detection
# --------------------------------------------------------------------------
RUL_ALERT_THRESHOLD = 40      # predicted RUL below this opens an incident
RUL_CRITICAL_THRESHOLD = 15   # predicted RUL below this is a critical incident
DRIFT_WINDOW = 10            # rolling window for per-sensor z-scores
DRIFT_Z_THRESHOLD = 3.0
DRIFT_PERSISTENCE = 6         # consecutive drifting cycles before raising
DRIFT_MIN_SENSORS = 2         # how many sensors must drift together
ANOMALY_QUANTILE = 0.995     # Isolation Forest threshold from training scores
INCIDENT_COOLDOWN_CYCLES = 30
SENSOR_WINDOW_CYCLES = 30

# --------------------------------------------------------------------------
# Replay
# --------------------------------------------------------------------------
REPLAY_ENGINES = 5
REPLAY_SPEED = 0.0       # 0 = as fast as possible; 1 = real time (1 cycle/second)
MQTT_HOST = "localhost"
MQTT_PORT = 1883
MQTT_TOPIC = "plantpilot/sensors"

# --------------------------------------------------------------------------
# Cost model -- synthetic but explicit assumptions for a narrow-body fleet.
# Per engine-hour of unavailability while the fleet is operating:
# --------------------------------------------------------------------------
COST_MODEL = {
    "lost_revenue_per_hour": 8_500.0,   # grounded engine / lost flight hours
    "planned_maintenance_cost": 12_000.0,
    "unplanned_failure_cost": 250_000.0,  # AOG, expedited parts, collateral damage
    "inspection_cost": 2_500.0,
    "fixed_interval_cycles": 100,       # baseline: maintain every 100 cycles
    "maintenance_duration_hours": 8.0,
    "planned_wait_hours": 12.0,         # time to slot a planned job
}

# --------------------------------------------------------------------------
# Fault-mode knowledge (heuristic engineering mapping, documented as such)
# --------------------------------------------------------------------------
# Groups are by the physical station each sensor reflects. Overlaps are
# intentional: a single sensor can respond to more than one module.
SENSOR_GROUPS: dict[str, list[str]] = {
    "fan_lpc": ["s1", "s2", "s5", "s6", "s8", "s10", "s13", "s18", "s19"],
    "hpc": ["s3", "s7", "s9", "s11", "s12", "s14", "s20", "s21"],
    "combustor": ["s4", "s12", "s16", "s8", "s9"],
    "hpt": ["s4", "s15", "s17", "s20", "s9"],
    "lpt": ["s4", "s11", "s15", "s17", "s21"],
}

# Fault modes used by the diagnosis agent. `part_id` links to mock inventory,
# `kb_tags` links to the knowledge base, `sensor_group` drives the ranking.
FAULT_MODES: list[dict] = [
    {
        "id": "HPC_DEGRADATION",
        "prior": 0.95,
        "name": "HPC blade fouling / erosion",
        "part_id": "HPC_BLADE_SET",
        "sensor_group": "hpc",
        "kb_tags": ["hpc", "compressor", "sop"],
        "severity": "high",
        "critical_asset": True,
    },
    {
        "id": "FAN_BEARING_WEAR",
        "prior": 0.8,
        "name": "Fan bearing wear",
        "part_id": "FAN_BEARING",
        "sensor_group": "fan_lpc",
        "kb_tags": ["bearing", "fan", "sop"],
        "severity": "high",
        "critical_asset": True,
    },
    {
        "id": "LUBE_PUMP_DEGRADATION",
        "prior": 0.25,
        "name": "Lube pump degradation",
        "part_id": "LUBE_PUMP",
        "sensor_group": "hpc",
        "kb_tags": ["lubrication", "sop"],
        "severity": "medium",
        "critical_asset": False,
    },
    {
        "id": "COMBUSTOR_LINER_DISTRESS",
        "prior": 0.6,
        "name": "Combustor liner distress",
        "part_id": "COMBUSTOR_LINER",
        "sensor_group": "combustor",
        "kb_tags": ["combustor", "sop"],
        "severity": "high",
        "critical_asset": True,
    },
    {
        "id": "HPT_SEAL_WEAR",
        "prior": 0.6,
        "name": "HPT seal wear",
        "part_id": "HPT_SEAL",
        "sensor_group": "hpt",
        "kb_tags": ["turbine", "sop"],
        "severity": "medium",
        "critical_asset": False,
    },
    {
        "id": "BLEED_VALVE_STICKING",
        "prior": 0.4,
        "name": "Bleed valve sticking",
        "part_id": "BLEED_VALVE",
        "sensor_group": "hpc",
        "kb_tags": ["bleed", "compressor", "sop"],
        "severity": "low",
        "critical_asset": False,
    },
]

# Allowed actions the safety/policy agent will accept.
ALLOWED_ACTIONS = [
    "inspect_engine",
    "replace_part",
    "borescope_inspection",
    "create_work_order",
    "order_part",
    "ground_engine",
    "no_action",
    "escalate_to_engineering",
]

APPROVAL_REQUIRED_ACTIONS = {"replace_part", "ground_engine", "create_work_order"}
