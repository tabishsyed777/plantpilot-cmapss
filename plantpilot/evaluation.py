"""Held-out evaluation: detection, RUL accuracy, agents, citations, policy, cost.

All 25 held-out run-to-failure engines are replayed cycle by cycle.  For each
engine the evaluation records the first incident (lead time before failure),
every incident (false alarms), the agent outcome for the first incident
(citation validity, policy violations, approval, work order) and the downtime
cost compared with a fixed-interval maintenance baseline.

Cost assumptions live in :mod:`plantpilot.config` and are deliberately explicit.
"""

from __future__ import annotations

import json
from collections import Counter

from . import config
from .data import build_features
from .model import Metrics
from .planner import production_hours_between
from .runtime import Runtime, build_runtime

FALSE_ALARM_RUL = 100      # an alert with more than this much true RUL left is a false alarm
AOG_HOURS = 24.0          # unplanned failure grounds the engine for a day
FAILURE_GRACE = 10        # cycles after a fixed-interval service within which no failure is charged


# --------------------------------------------------------------------------
# per-engine detection
# --------------------------------------------------------------------------
def _engine_eval(runtime: Runtime, engine_id: int) -> dict:
    incidents = runtime.replay_engine(engine_id)
    frame = runtime.data.train[runtime.data.train["unit"] == engine_id]
    failure_cycle = int(frame["cycle"].max())

    annotated = []
    for incident in incidents:
        true_rul = max(0, failure_cycle - incident.cycle)
        annotated.append({
            "incident_id": incident.incident_id,
            "cycle": incident.cycle,
            "severity": incident.severity,
            "rul_pred": round(incident.rul_pred, 2),
            "true_rul": true_rul,
            "error": round(incident.rul_pred - true_rul, 2),
            "false_alarm": true_rul > FALSE_ALARM_RUL,
        })

    first = annotated[0] if annotated else None
    return {
        "engine_id": engine_id,
        "failure_cycle": failure_cycle,
        "incidents": len(annotated),
        "first_incident_cycle": first["cycle"] if first else None,
        "first_true_rul": first["true_rul"] if first else None,
        "first_rul_pred": first["rul_pred"] if first else None,
        "lead_time_cycles": (failure_cycle - first["cycle"]) if first else None,
        "false_alarms": sum(1 for a in annotated if a["false_alarm"]),
        "rul_abs_errors": [abs(a["error"]) for a in annotated],
        "annotated": annotated,
        "first_incident": incidents[0] if incidents else None,
    }


# --------------------------------------------------------------------------
# agents
# --------------------------------------------------------------------------
def _agent_eval(runtime: Runtime, incident) -> dict:
    result = runtime.handle_incident(incident, auto_approve=True)
    state = result["state"]
    retrieved = {c["chunk_id"] for c in state.get("retrieved", [])}
    claims = state.get("claims", [])
    cited = [cid for claim in claims for cid in claim.get("citations", [])]
    valid = [cid for cid in cited if cid in retrieved and runtime.kb.get(cid) is not None]
    policy = state.get("policy") or {}
    work_order = state.get("work_order") or {}
    plan = state.get("plan") or {}
    top = state.get("top_fault") or {}
    return {
        "incident_id": incident.incident_id,
        "engine_id": incident.engine_id,
        "status": result["status"],
        "claims": len(claims),
        "claims_without_citations": sum(1 for c in claims if not c.get("cited")),
        "citations": len(cited),
        "valid_citations": len(valid),
        "invalid_citations": len(cited) - len(valid),
        "policy_violations": len(policy.get("violations", [])),
        "policy_allowed": bool(policy.get("allowed")),
        "requires_approval": bool(policy.get("requires_approval")),
        "approval": (state.get("approval") or {}).get("decision"),
        "work_order_created": bool(work_order.get("work_order_id")),
        "work_order_id": work_order.get("work_order_id"),
        "action": (state.get("recommendation") or {}).get("action"),
        "part_substitution": state.get("part_note", ""),
        "plan": plan,
        "top_fault": top.get("name"),
        "top_confidence": top.get("confidence"),
    }


# --------------------------------------------------------------------------
# cost model
# --------------------------------------------------------------------------
def predictive_cost(engine: dict, agent: dict) -> dict:
    c = config.COST_MODEL
    plan = agent.get("plan") or {}
    start = int(engine["first_incident_cycle"]) + int(plan.get("start_hour", 0))
    end = start + int(c["maintenance_duration_hours"])
    downtime = production_hours_between(start, end)
    cost = c["planned_maintenance_cost"] + downtime * c["lost_revenue_per_hour"]
    unplanned = end > engine["failure_cycle"]
    if unplanned:
        aog = production_hours_between(engine["failure_cycle"], engine["failure_cycle"] + AOG_HOURS)
        downtime += aog
        cost += c["unplanned_failure_cost"] + aog * c["lost_revenue_per_hour"]
    return {"cost": round(cost, 2), "downtime_hours": round(downtime, 1),
            "unplanned": unplanned, "maintenance_events": 1}


def fixed_interval_cost(engine: dict) -> dict:
    c = config.COST_MODEL
    interval = int(c["fixed_interval_cycles"])
    duration = int(c["maintenance_duration_hours"])
    cost = 0.0
    downtime = 0.0
    events = 0
    last_service = 0
    cycle = interval
    while cycle < engine["failure_cycle"]:
        hours = production_hours_between(cycle, cycle + duration)
        downtime += hours
        cost += c["planned_maintenance_cost"] + hours * c["lost_revenue_per_hour"]
        events += 1
        last_service = cycle
        cycle += interval
    # a fixed-interval programme that serviced the engine just before failure
    # gets the benefit of the doubt for FAILURE_GRACE cycles
    caught = last_service and (engine["failure_cycle"] - last_service) <= FAILURE_GRACE
    if not caught:
        aog = production_hours_between(engine["failure_cycle"],
                                       engine["failure_cycle"] + AOG_HOURS)
        downtime += aog
        cost += c["unplanned_failure_cost"] + aog * c["lost_revenue_per_hour"]
    return {"cost": round(cost, 2), "downtime_hours": round(downtime, 1),
            "unplanned": not caught, "maintenance_events": events}


# --------------------------------------------------------------------------
# main entry point
# --------------------------------------------------------------------------
def evaluate(runtime: Runtime | None = None, limit_engines: int | None = None,
             run_agents: bool = True) -> dict:
    runtime = runtime or build_runtime()
    holdout = runtime.holdout[:limit_engines] if limit_engines else runtime.holdout

    # official test-set RUL metrics with the loaded model
    test = runtime.data.test
    test_features = build_features(test, runtime.model.sensors)
    last_idx = test.groupby("unit")["cycle"].idxmax()
    metrics_test = Metrics.compute(
        test.loc[last_idx, "rul"].to_numpy(),
        runtime.model.predict(test_features.loc[last_idx]),
    )

    engine_results = []
    for engine_id in holdout:
        engine = _engine_eval(runtime, engine_id)
        agent = None
        if run_agents and engine["first_incident"] is not None:
            agent = _agent_eval(runtime, engine["first_incident"])
        engine_results.append({"engine": engine, "agent": agent})

    engines = [r["engine"] for r in engine_results]
    agents = [r["agent"] for r in engine_results if r["agent"] is not None]
    leads = [e["lead_time_cycles"] for e in engines if e["lead_time_cycles"] is not None]
    total_incidents = sum(e["incidents"] for e in engines)
    false_alarms = sum(e["false_alarms"] for e in engines)
    rul_errors = [err for e in engines for err in e["rul_abs_errors"]]
    first_errors = [
        (e["first_rul_pred"] - e["first_true_rul"])
        for e in engines if e["first_incident_cycle"] is not None
    ]

    citations = sum(a["citations"] for a in agents)
    valid_citations = sum(a["valid_citations"] for a in agents)
    claims = sum(a["claims"] for a in agents)
    claims_without = sum(a["claims_without_citations"] for a in agents)
    policy_violations = sum(a["policy_violations"] for a in agents)
    approvals = Counter(a["approval"] for a in agents)

    pred_costs = []
    fixed_costs = []
    for record in engine_results:
        engine, agent = record["engine"], record["agent"]
        if agent is None:
            continue
        pred = predictive_cost(engine, agent)
        fixed = fixed_interval_cost(engine)
        pred_costs.append(pred)
        fixed_costs.append(fixed)

    pred_total = sum(c["cost"] for c in pred_costs)
    fixed_total = sum(c["cost"] for c in fixed_costs)
    savings = fixed_total - pred_total
    cost_block = {
        "predictive_cost": round(pred_total, 2),
        "fixed_interval_cost": round(fixed_total, 2),
        "savings": round(savings, 2),
        "savings_pct": round(100 * savings / fixed_total, 1) if fixed_total else 0.0,
        "predictive_downtime_hours": round(sum(c["downtime_hours"] for c in pred_costs), 1),
        "fixed_downtime_hours": round(sum(c["downtime_hours"] for c in fixed_costs), 1),
        "predictive_unplanned": sum(1 for c in pred_costs if c["unplanned"]),
        "fixed_unplanned": sum(1 for c in fixed_costs if c["unplanned"]),
        "engines_compared": len(pred_costs),
        "assumptions": dict(config.COST_MODEL),
    }

    report = {
        "subset": runtime.data.subset,
        "engines_evaluated": len(engines),
        "rul_model": {
            "official_test": metrics_test.as_dict(),
            "test_rmse": metrics_test.rmse,
            "test_nasa_score": metrics_test.nasa_score,
            "detection_abs_mae": round(sum(rul_errors) / len(rul_errors), 2) if rul_errors else None,
            "first_alert_rmse": round(
                (sum(e * e for e in first_errors) / len(first_errors)) ** 0.5, 2
            ) if first_errors else None,
        },
        "detection": {
            "engines": len(engines),
            "engines_with_incident": sum(1 for e in engines if e["incidents"]),
            "detection_rate": round(
                sum(1 for e in engines if e["incidents"]) / len(engines), 4
            ) if engines else 0.0,
            "incidents_total": total_incidents,
            "false_alarms": false_alarms,
            "false_alarm_rate": round(false_alarms / total_incidents, 4) if total_incidents else 0.0,
            "mean_lead_time": round(sum(leads) / len(leads), 1) if leads else None,
            "median_lead_time": _median(leads),
            "min_lead_time": min(leads) if leads else None,
            "max_lead_time": max(leads) if leads else None,
        },
        "agents": {
            "incidents_processed": len(agents),
            "claims": claims,
            "claims_without_citations": claims_without,
            "citations": citations,
            "valid_citations": valid_citations,
            "citation_validity": round(valid_citations / citations, 4) if citations else 1.0,
            "policy_violations": policy_violations,
            "approvals": dict(approvals),
            "work_orders_created": sum(1 for a in agents if a["work_order_created"]),
            "part_substitutions": sum(1 for a in agents if a["part_substitution"]),
            "top_faults": dict(Counter(a["top_fault"] for a in agents if a["top_fault"])),
        },
        "cost": cost_block,
        "engines": [
            {
                "engine_id": r["engine"]["engine_id"],
                "failure_cycle": r["engine"]["failure_cycle"],
                "incidents": r["engine"]["incidents"],
                "first_incident_cycle": r["engine"]["first_incident_cycle"],
                "lead_time_cycles": r["engine"]["lead_time_cycles"],
                "false_alarms": r["engine"]["false_alarms"],
                "agent": (
                    {k: v for k, v in r["agent"].items() if k != "plan"}
                    if r["agent"] else None
                ),
            }
            for r in engine_results
        ],
    }
    return report


def _median(values: list) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    n = len(ordered)
    mid = n // 2
    return float(ordered[mid]) if n % 2 else (ordered[mid - 1] + ordered[mid]) / 2


# --------------------------------------------------------------------------
# rendering
# --------------------------------------------------------------------------
def render_markdown(report: dict) -> str:
    d = report["detection"]
    a = report["agents"]
    c = report["cost"]
    r = report["rul_model"]
    lines = [
        "# PlantPilot evaluation report",
        "",
        f"Subset **{report['subset']}** - {report['engines_evaluated']} held-out engines.",
        "",
        "## RUL model",
        "",
        "| metric | value |",
        "|---|---|",
        f"| RMSE (official test) | {r['official_test']['rmse']:.2f} |",
        f"| NASA score (official test) | {r['official_test']['nasa_score']:.1f} |",
        f"| MAE over all incidents | {r['detection_abs_mae']} |",
        f"| RMSE at first alert | {r['first_alert_rmse']} |",
        "",
        "## Detection (held-out, run-to-failure)",
        "",
        "| metric | value |",
        "|---|---|",
        f"| engines with an incident | {d['engines_with_incident']}/{d['engines']} |",
        f"| incidents | {d['incidents_total']} |",
        f"| false alarms (true RUL > {FALSE_ALARM_RUL}) | {d['false_alarms']} ({d['false_alarm_rate']:.1%}) |",
        f"| mean lead time (cycles) | {d['mean_lead_time']} |",
        f"| median / min / max lead | {d['median_lead_time']} / {d['min_lead_time']} / {d['max_lead_time']} |",
        "",
        "## Agent run (first incident per engine)",
        "",
        "| metric | value |",
        "|---|---|",
        f"| incidents processed | {a['incidents_processed']} |",
        f"| citation validity | {a['citation_validity']:.1%} ({a['valid_citations']}/{a['citations']}) |",
        f"| claims without citations | {a['claims_without_citations']} |",
        f"| policy violations (target 0) | {a['policy_violations']} |",
        f"| work orders created | {a['work_orders_created']} |",
        f"| approvals | {a['approvals']} |",
        "",
        "## Downtime cost vs fixed-interval baseline",
        "",
        "| strategy | cost | downtime h | unplanned failures |",
        "|---|---|---|---|",
        f"| predictive (PlantPilot) | ${c['predictive_cost']:,.0f} | {c['predictive_downtime_hours']} | {c['predictive_unplanned']} |",
        f"| fixed interval ({c['assumptions']['fixed_interval_cycles']} cycles) | ${c['fixed_interval_cost']:,.0f} | {c['fixed_downtime_hours']} | {c['fixed_unplanned']} |",
        "",
        f"**Savings: ${c['savings']:,.0f} ({c['savings_pct']}%)** over {c['engines_compared']} engines.",
        "",
        "Cost assumptions (synthetic, configurable in `plantpilot/config.py`): "
        + json.dumps(c["assumptions"]),
        "",
    ]
    return "\n".join(lines)


def write_report(report: dict) -> tuple[str, str]:
    config.ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
    config.EVAL_REPORT_PATH.write_text(json.dumps(report, indent=2))
    config.EVAL_REPORT_MD_PATH.write_text(render_markdown(report))
    return str(config.EVAL_REPORT_PATH), str(config.EVAL_REPORT_MD_PATH)
