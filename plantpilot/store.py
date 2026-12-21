"""DuckDB persistence for telemetry, incidents, agent events and work orders.

TimescaleDB would be the production choice for high-rate telemetry; DuckDB is
used here as the self-contained, columnar alternative (the spec explicitly
allows it).  All JSON payloads are stored as TEXT so the schema stays simple
and portable.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime
from pathlib import Path

import duckdb

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS telemetry (
    run_id VARCHAR, engine_id INTEGER, cycle INTEGER, ts TIMESTAMP,
    sensors VARCHAR, rul_pred DOUBLE, anomaly_score DOUBLE, dropped BOOLEAN
);
CREATE TABLE IF NOT EXISTS incidents (
    incident_id VARCHAR PRIMARY KEY, run_id VARCHAR, engine_id INTEGER, cycle INTEGER,
    ts TIMESTAMP, severity VARCHAR, reasons VARCHAR, rul_pred DOUBLE,
    drifted_sensors VARCHAR, anomaly_score DOUBLE, sensor_window VARCHAR, status VARCHAR
);
CREATE SEQUENCE IF NOT EXISTS agent_event_seq;
CREATE TABLE IF NOT EXISTS agent_events (
    seq BIGINT DEFAULT nextval('agent_event_seq'),
    event_id VARCHAR PRIMARY KEY, incident_id VARCHAR, agent VARCHAR, status VARCHAR,
    summary VARCHAR, payload VARCHAR, ts TIMESTAMP
);
CREATE TABLE IF NOT EXISTS work_orders (
    work_order_id VARCHAR PRIMARY KEY, incident_id VARCHAR, engine_id INTEGER,
    part_id VARCHAR, action VARCHAR, priority VARCHAR, status VARCHAR,
    scheduled_start TIMESTAMP, scheduled_end TIMESTAMP, lost_hours DOUBLE,
    cost_estimate DOUBLE, citations VARCHAR, payload VARCHAR, created_at TIMESTAMP
);
CREATE TABLE IF NOT EXISTS approvals (
    approval_id VARCHAR PRIMARY KEY, work_order_id VARCHAR, decision VARCHAR,
    approver VARCHAR, comment VARCHAR, ts TIMESTAMP
);
"""


def _json(value) -> str:
    return json.dumps(value, default=str)


def _loads(value):
    if value is None:
        return None
    try:
        return json.loads(value)
    except (TypeError, json.JSONDecodeError):
        return value


def _records(con: duckdb.DuckDBPyConnection, sql: str, params=()) -> list[dict]:
    cursor = con.execute(sql, params)
    names = [d[0] for d in cursor.description]
    out = []
    for row in cursor.fetchall():
        record = dict(zip(names, row))
        for key, value in record.items():
            if isinstance(value, datetime):
                record[key] = value.isoformat()
        out.append(record)
    return out


class Store:
    """Small repository around a DuckDB connection."""

    def __init__(self, path: str | Path | None = None):
        self.path = str(path if path is not None else config.DB_PATH)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self.con = duckdb.connect(self.path)
        self.con.execute(SCHEMA)

    # -- lifecycle ---------------------------------------------------------
    def close(self) -> None:
        self.con.close()

    def reset(self) -> None:
        for table in ("telemetry", "incidents", "agent_events", "work_orders", "approvals"):
            self.con.execute(f"DELETE FROM {table}")

    # -- telemetry ---------------------------------------------------------
    def insert_telemetry(self, run_id: str, engine_id: int, cycle: int, ts: datetime,
                         sensors: dict, rul_pred: float, anomaly_score: float,
                         dropped: bool = False) -> None:
        self.con.execute(
            "INSERT INTO telemetry VALUES (?,?,?,?,?,?,?,?)",
            [run_id, engine_id, cycle, ts, _json(sensors), float(rul_pred),
             float(anomaly_score), bool(dropped)],
        )

    # -- incidents ---------------------------------------------------------
    def record_incident(self, run_id: str, incident, ts: datetime | None = None) -> None:
        self.con.execute(
            "INSERT OR REPLACE INTO incidents VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            [
                incident.incident_id, run_id, incident.engine_id, incident.cycle,
                ts or datetime.utcnow(), incident.severity, _json(incident.reasons),
                float(incident.rul_pred), _json(incident.drifted_sensors),
                float(incident.anomaly_score), _json(incident.window), "open",
            ],
        )

    def set_incident_status(self, incident_id: str, status: str) -> None:
        self.con.execute("UPDATE incidents SET status=? WHERE incident_id=?", [status, incident_id])

    def fetch_incidents(self, limit: int = 50, run_id: str | None = None) -> list[dict]:
        sql = "SELECT * FROM incidents"
        params: list = []
        if run_id:
            sql += " WHERE run_id=?"
            params.append(run_id)
        sql += " ORDER BY cycle DESC LIMIT ?"
        params.append(limit)
        rows = _records(self.con, sql, params)
        for row in rows:
            row["reasons"] = _loads(row["reasons"])
            row["drifted_sensors"] = _loads(row["drifted_sensors"])
            row["sensor_window"] = _loads(row["sensor_window"])
        return rows

    def fetch_incident(self, incident_id: str) -> dict | None:
        rows = _records(self.con, "SELECT * FROM incidents WHERE incident_id=?", [incident_id])
        if not rows:
            return None
        row = rows[0]
        for key in ("reasons", "drifted_sensors", "sensor_window"):
            row[key] = _loads(row[key])
        return row

    # -- agent events ------------------------------------------------------
    def log_event(self, incident_id: str, agent: str, status: str, summary: str,
                  payload: dict | None = None, ts: datetime | None = None) -> str:
        event_id = uuid.uuid4().hex[:12]
        self.con.execute(
            "INSERT INTO agent_events (event_id, incident_id, agent, status, summary, payload, ts)"
            " VALUES (?,?,?,?,?,?,?)",
            [event_id, incident_id, agent, status, summary, _json(payload or {}),
             ts or datetime.utcnow()],
        )
        return event_id

    def fetch_events(self, incident_id: str) -> list[dict]:
        rows = _records(
            self.con,
            "SELECT * FROM agent_events WHERE incident_id=? ORDER BY seq",
            [incident_id],
        )
        for row in rows:
            row["payload"] = _loads(row["payload"])
        return rows

    # -- work orders / approvals ------------------------------------------
    def create_work_order(self, incident_id: str, engine_id: int, part_id: str, action: str,
                          priority: str, status: str = "pending_approval",
                          scheduled_start: datetime | None = None,
                          scheduled_end: datetime | None = None,
                          lost_hours: float = 0.0, cost_estimate: float = 0.0,
                          citations: list | None = None, payload: dict | None = None) -> str:
        work_order_id = f"WO-{uuid.uuid4().hex[:8].upper()}"
        self.con.execute(
            "INSERT INTO work_orders VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            [
                work_order_id, incident_id, engine_id, part_id, action, priority, status,
                scheduled_start, scheduled_end, float(lost_hours), float(cost_estimate),
                _json(citations or []), _json(payload or {}), datetime.utcnow(),
            ],
        )
        return work_order_id

    def update_work_order_status(self, work_order_id: str, status: str,
                                 payload: dict | None = None) -> None:
        if payload is not None:
            self.con.execute(
                "UPDATE work_orders SET status=?, payload=? WHERE work_order_id=?",
                [status, _json(payload), work_order_id],
            )
        else:
            self.con.execute(
                "UPDATE work_orders SET status=? WHERE work_order_id=?",
                [status, work_order_id],
            )

    def fetch_work_orders(self, status: str | None = None, limit: int = 50) -> list[dict]:
        sql = "SELECT * FROM work_orders"
        params: list = []
        if status:
            sql += " WHERE status=?"
            params.append(status)
        sql += " ORDER BY created_at DESC LIMIT ?"
        params.append(limit)
        rows = _records(self.con, sql, params)
        for row in rows:
            row["citations"] = _loads(row["citations"])
            row["payload"] = _loads(row["payload"])
        return rows

    def add_approval(self, work_order_id: str, decision: str, approver: str,
                     comment: str = "") -> None:
        self.con.execute(
            "INSERT INTO approvals VALUES (?,?,?,?,?,?)",
            [uuid.uuid4().hex[:12], work_order_id, decision, approver, comment,
             datetime.utcnow()],
        )

    def fetch_approvals(self, work_order_id: str | None = None) -> list[dict]:
        if work_order_id:
            return _records(self.con, "SELECT * FROM approvals WHERE work_order_id=? ORDER BY ts",
                            [work_order_id])
        return _records(self.con, "SELECT * FROM approvals ORDER BY ts")

    def pending_approvals(self) -> list[dict]:
        return self.fetch_work_orders(status="pending_approval")

    # -- misc --------------------------------------------------------------
    def count(self, table: str) -> int:
        return int(self.con.execute(f"SELECT count(*) FROM {table}").fetchone()[0])

    def summary(self) -> dict:
        return {
            "telemetry": self.count("telemetry"),
            "incidents": self.count("incidents"),
            "agent_events": self.count("agent_events"),
            "work_orders": self.count("work_orders"),
            "approvals": self.count("approvals"),
        }
