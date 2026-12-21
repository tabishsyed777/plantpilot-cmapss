"""LangGraph nodes for the incident-handling workflow.

Each node is a small deterministic function over :class:`IncidentState`; the
only non-deterministic parts are the tools it calls (and those are seeded when
fault injection is enabled).
"""

from __future__ import annotations

import math
from datetime import datetime, timedelta

from .. import config
from ..planner import MaintenanceJob, is_production_hour, production_hours_between
from .state import IncidentState, event
from .tools import AgentTools


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------
def _mean(values: list[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def _std(values: list[float]) -> float:
    if len(values) < 2:
        return 0.0
    mean = _mean(values)
    return math.sqrt(sum((v - mean) ** 2 for v in values) / (len(values) - 1))


def _emit(tools: AgentTools, state: IncidentState, agent: str, status: str,
          summary: str, **payload) -> dict:
    tools.log(state.get("incident_id", ""), agent, status, summary, payload)
    return event(agent, status, summary, **payload)


def rank_sensors(window: list[dict], focus: list[str]) -> list[dict]:
    """Rank sensors by change between the start and end of the window."""
    if not window:
        return []
    n = len(window)
    k = max(3, min(10, n // 3 or 3))
    early, late = window[:k], window[-k:]
    sensors = [s for s in config.SENSOR_COLS if s in window[0]]
    focus_set = set(focus)
    ranked: list[dict] = []
    for sensor in sensors:
        e = [float(r[sensor]) for r in early if sensor in r]
        l = [float(r[sensor]) for r in late if sensor in r]
        if not e or not l:
            continue
        em, lm = _mean(e), _mean(l)
        scale = _std(e) or _std([float(r[sensor]) for r in window if sensor in r]) or 1.0
        z = (lm - em) / scale
        ranked.append({
            "sensor": sensor,
            "early_mean": round(em, 4),
            "late_mean": round(lm, 4),
            "delta": round(lm - em, 4),
            "z": round(z, 3),
            "abs_z": abs(z),
            "direction": "rising" if z >= 0 else "falling",
            "drifted": sensor in focus_set,
        })
    ranked.sort(key=lambda r: (-int(r["drifted"]), -r["abs_z"]))
    return ranked


# --------------------------------------------------------------------------
# monitor
# --------------------------------------------------------------------------
def make_monitor_node(tools: AgentTools):
    def monitor(state: IncidentState) -> dict:
        rul = float(state.get("rul_pred", 0.0))
        summary = (
            f"Incident {state['incident_id']} opened for engine {state['engine_id']} "
            f"at cycle {state['cycle']}: predicted RUL {rul:.1f}, "
            f"severity {state.get('severity', 'warning')}"
        )
        monitor_info = {
            "incident_id": state["incident_id"],
            "engine_id": state["engine_id"],
            "cycle": state["cycle"],
            "rul_pred": rul,
            "severity": state.get("severity", "warning"),
            "drifted_sensors": state.get("drifted_sensors", []),
            "window_cycles": len(state.get("sensor_window", [])),
            "anomaly_score": state.get("anomaly_score", 0.0),
            "incident_status": "open",
        }
        return {
            "monitor": monitor_info,
            "events": [_emit(tools, state, "monitor", "incident_opened", summary, **monitor_info)],
        }

    return monitor


# --------------------------------------------------------------------------
# diagnosis
# --------------------------------------------------------------------------
def make_diagnosis_node(tools: AgentTools):
    def diagnosis(state: IncidentState) -> dict:
        window = state.get("sensor_window") or []
        focus = state.get("drifted_sensors") or []
        ranking = rank_sensors(window, focus)
        top_sensors = [r["sensor"] for r in ranking[:8]]
        focus_set = set(focus) or set(top_sensors[:4])

        modes: list[dict] = []
        retrieved: dict[str, dict] = {}
        errors: list[str] = []

        for mode in config.FAULT_MODES:
            group = set(config.SENSOR_GROUPS[mode["sensor_group"]])
            overlap = len(focus_set & group) / max(1, len(focus_set))
            rank_bonus = sum(1 for s in top_sensors[:5] if s in group) / 5.0
            sensor_score = 0.7 * overlap + 0.3 * rank_bonus
            group_sensors = [s for s in top_sensors if s in group][:5] or sorted(group)[:4]
            query = f"{mode['name']} {mode['sensor_group']} sensors {' '.join(group_sensors)}"
            chunks, error = tools.retrieve(query, k=3)
            if error:
                errors.append(f"retrieval for {mode['id']}: {error}")
            for chunk in chunks:
                retrieved[chunk["chunk_id"]] = chunk
            modes.append({
                "id": mode["id"],
                "name": mode["name"],
                "part_id": mode["part_id"],
                "sensor_group": mode["sensor_group"],
                "severity": mode["severity"],
                "critical_asset": mode["critical_asset"],
                "kb_tags": mode["kb_tags"],
                "prior": mode.get("prior", 0.5),
                "sensor_score": round(sensor_score, 4),
                "retrieval_score": round(sum(c["score"] for c in chunks), 6),
                "citations": [c["chunk_id"] for c in chunks],
                "evidence": [c["citation"] for c in chunks],
            })

        max_retrieval = max((m["retrieval_score"] for m in modes), default=0.0) or 1.0
        for mode in modes:
            mode["total"] = round(
                0.55 * mode["sensor_score"]
                + 0.30 * (mode["retrieval_score"] / max_retrieval)
                + 0.15 * mode.get("prior", 0.5),
                5,
            )
        modes.sort(key=lambda m: (-m["total"], m["id"]))
        top = modes[:3]
        top_ids = {m["id"] for m in top}
        denominator = sum(m["total"] for m in top) or 1.0
        for mode in modes:
            mode["confidence"] = round(mode["total"] / denominator, 3) if mode["id"] in top_ids else 0.0

        process_chunks, process_error = tools.retrieve(
            "maintenance work order approval airworthiness procedure documentation", k=2
        )
        if process_error:
            errors.append(f"process retrieval: {process_error}")
        for chunk in process_chunks:
            retrieved[chunk["chunk_id"]] = chunk

        claims = []
        for i, mode in enumerate(top, start=1):
            claims.append({
                "claim_id": f"C{i}",
                "claim": f"{mode['name']} is a possible fault mode",
                "fault_mode_id": mode["id"],
                "confidence": mode["confidence"],
                "citations": mode["citations"],
                "cited": bool(mode["citations"]),
            })
        if process_chunks:
            claims.append({
                "claim_id": f"C{len(claims) + 1}",
                "claim": "Work-order approval follows the documented maintenance programme",
                "fault_mode_id": None,
                "confidence": None,
                "citations": [c["chunk_id"] for c in process_chunks],
                "cited": True,
            })

        top_fault = dict(top[0])
        top_fault["evidence"] = top[0]["evidence"]

        self_check = {
            "claims": len(claims),
            "claims_without_citations": sum(1 for c in claims if not c["cited"]),
        }
        return {
            "sensor_ranking": ranking[:12],
            "retrieved": list(retrieved.values()),
            "fault_modes": modes[:5],
            "claims": claims,
            "top_fault": top_fault,
            "events": [_emit(
                tools, state, "diagnosis", "ranked",
                f"Top fault mode: {top_fault['name']} ({top_fault['confidence']:.0%}) "
                f"with {len(top_fault['citations'])} citation(s)",
                top_fault_id=top_fault["id"],
                confidence=top_fault["confidence"],
                citations=top_fault["citations"],
                claims=self_check,
                drifted_sensors=focus,
            )],
            "errors": errors,
        }

    return diagnosis


# --------------------------------------------------------------------------
# parts
# --------------------------------------------------------------------------
def make_parts_node(tools: AgentTools):
    def parts(state: IncidentState) -> dict:
        top = state.get("top_fault") or {}
        primary = top.get("part_id", "HPC_BLADE_SET")
        check, error = tools.check_part(primary)
        note = ""
        chosen = primary
        if error:
            check = {"part_id": primary, "found": False, "in_stock": False,
                     "error": error}
        elif check and not check.get("in_stock") and check.get("alternate_in_stock"):
            alternate = check["alternate"]
            alt_check, _ = tools.check_part(alternate)
            if alt_check and alt_check.get("in_stock"):
                chosen = alternate
                note = (f"{primary} out of stock ({check.get('lead_time_days')}d lead); "
                        f"substituting alternate {alternate}")
                check = {**alt_check, "substituted_for": primary,
                         "primary_lead_time_days": check.get("lead_time_days")}
        if check and not check.get("in_stock"):
            note = note or (f"{chosen} out of stock; lead time "
                            f"{check.get('lead_time_days', '?')} days")

        status = "available" if (check or {}).get("in_stock") else "unavailable"
        return {
            "part_id": chosen,
            "part_check": check or {},
            "part_note": note,
            "events": [_emit(
                tools, state, "parts", status,
                f"Part {chosen}: {status}" + (f" - {note}" if note else ""),
                part=check, chosen_part=chosen, note=note, error=error,
            )],
            "errors": [f"inventory: {error}"] if error else [],
        }

    return parts


# --------------------------------------------------------------------------
# planner
# --------------------------------------------------------------------------
def make_planner_node(tools: AgentTools):
    def planner(state: IncidentState) -> dict:
        check = state.get("part_check") or {}
        in_stock = bool(check.get("in_stock"))
        lead_days = 0 if in_stock else int(check.get("lead_time_days") or 0)
        earliest = 2.0 + lead_days * 24.0
        severity = state.get("severity", "warning")
        weight = config.COST_MODEL["lost_revenue_per_hour"] * (
            1.5 if severity == "critical" else 1.0
        )
        job = MaintenanceJob(
            job_id=state["incident_id"],
            engine_id=int(state["engine_id"]),
            duration_hours=config.COST_MODEL["maintenance_duration_hours"],
            earliest_start_hour=earliest,
            priority_weight=weight,
            part_id=state.get("part_id"),
            description=(state.get("top_fault") or {}).get("name", ""),
        )
        horizon = int(earliest) + 72
        result, error = tools.plan([job], horizon_hours=horizon)

        now = datetime.utcnow()
        if result is not None and result.scheduled:
            s = result.scheduled[0]
            plan = {
                "status": result.status,
                "solver": result.status,
                "job_id": s.job_id,
                "crew_id": s.crew_id,
                "start_hour": s.start_hour,
                "end_hour": s.end_hour,
                "wait_hours": round(s.wait_hours, 1),
                "lost_production_hours": round(s.lost_production_hours, 1),
                "lost_cost": round(s.lost_cost, 2),
                "earliest_start_hour": earliest,
                "scheduled_start": (now + timedelta(hours=s.start_hour)).isoformat(timespec="minutes"),
                "scheduled_end": (now + timedelta(hours=s.end_hour)).isoformat(timespec="minutes"),
                "fallback": False,
            }
        else:
            start = math.ceil(earliest)
            while not is_production_hour(start):
                start += 1
            duration = int(math.ceil(config.COST_MODEL["maintenance_duration_hours"]))
            lost = production_hours_between(earliest, start + duration)
            plan = {
                "status": "FALLBACK",
                "solver": result.status if result else "UNAVAILABLE",
                "job_id": job.job_id,
                "crew_id": 0,
                "start_hour": start,
                "end_hour": start + duration,
                "wait_hours": round(start - earliest, 1),
                "lost_production_hours": round(lost, 1),
                "lost_cost": round(lost * weight, 2),
                "earliest_start_hour": earliest,
                "scheduled_start": (now + timedelta(hours=start)).isoformat(timespec="minutes"),
                "scheduled_end": (now + timedelta(hours=start + duration)).isoformat(timespec="minutes"),
                "fallback": True,
                "error": error,
            }
        return {
            "plan": plan,
            "events": [_emit(
                tools, state, "planner", "scheduled" if not plan["fallback"] else "fallback",
                f"Maintenance slot: start +{plan['start_hour']}h, crew {plan['crew_id']}, "
                f"lost {plan['lost_production_hours']}h (${plan['lost_cost']:,.0f})",
                plan=plan,
            )],
            "errors": [f"planner: {error}"] if error else [],
        }

    return planner


# --------------------------------------------------------------------------
# safety / policy
# --------------------------------------------------------------------------
def make_safety_node(tools: AgentTools):
    def safety(state: IncidentState) -> dict:
        top = state.get("top_fault") or {}
        part = state.get("part_check") or {}
        rul = float(state.get("rul_pred", config.RUL_CAP))
        citations = list(top.get("citations") or [])
        part_lead = float(part.get("lead_time_days") or 0) * 24.0
        max_wait = 48.0

        if rul <= config.RUL_CRITICAL_THRESHOLD:
            action = "ground_engine"
        elif rul > config.RUL_ALERT_THRESHOLD:
            # early drift-only warning: inspect before replacing anything
            action = "inspect_engine"
        elif not part.get("in_stock") and part_lead > max_wait and not part.get("alternate_in_stock"):
            action = "inspect_engine"
        else:
            action = "replace_part"

        base = {
            "engine_id": state["engine_id"],
            "incident_id": state["incident_id"],
            "part_id": state.get("part_id"),
            "citations": citations,
            "severity": state.get("severity", "warning"),
            "rul": rul,
            "part": part,
            "critical_asset": bool(top.get("critical_asset")),
        }
        recommendation = {**base, "action": action}
        result = tools.evaluate_policy(recommendation, {"max_wait_hours": max_wait})
        original_action = action
        fallback_action = None

        if not result.allowed:
            for alternate in ("inspect_engine", "escalate_to_engineering", "no_action"):
                if alternate == action:
                    continue
                candidate = {**base, "action": alternate}
                candidate_result = tools.evaluate_policy(candidate, {"max_wait_hours": max_wait})
                if candidate_result.allowed:
                    recommendation, result = candidate, candidate_result
                    fallback_action = alternate
                    break

        policy_dict = {
            **result.as_dict(),
            "original_action": original_action,
            "fallback_action": fallback_action,
            "max_wait_hours": max_wait,
        }

        pending_work_order_id = None
        if tools.store is not None and result.allowed:
            plan = state.get("plan") or {}
            pending_work_order_id = tools.store.create_work_order(
                incident_id=state["incident_id"],
                engine_id=int(state["engine_id"]),
                part_id=recommendation.get("part_id") or "",
                action=recommendation["action"],
                priority="AOG" if state.get("severity") == "critical" else "high",
                status="pending_approval",
                scheduled_start=None,
                scheduled_end=None,
                lost_hours=float(plan.get("lost_production_hours", 0.0)),
                cost_estimate=float(plan.get("lost_cost", 0.0)),
                citations=citations,
                payload={"recommendation": recommendation, "plan": plan},
            )

        status = "allowed" if result.allowed else "blocked"
        return {
            "recommendation": recommendation,
            "policy": policy_dict,
            "pending_work_order_id": pending_work_order_id,
            "events": [_emit(
                tools, state, "safety", status,
                f"Policy {status} for action '{recommendation['action']}'"
                + (f" (fallback from '{original_action}')" if fallback_action else "")
                + f"; {len(result.violations)} violation(s)",
                violations=[v.as_dict() for v in result.violations],
                requires_approval=result.requires_approval,
                action=recommendation["action"],
            )],
        }

    return safety


# --------------------------------------------------------------------------
# human approval gate (LangGraph interrupt)
# --------------------------------------------------------------------------
def make_approval_node(tools: AgentTools):
    from langgraph.types import interrupt

    def approval(state: IncidentState) -> dict:
        payload = {
            "incident_id": state["incident_id"],
            "engine_id": state["engine_id"],
            "work_order": state.get("recommendation"),
            "policy": state.get("policy"),
            "plan": state.get("plan"),
            "pending_work_order_id": state.get("pending_work_order_id"),
        }
        decision = interrupt(payload)
        if isinstance(decision, str):
            decision = {"decision": decision}
        decision = {
            "decision": "approve",
            "approver": "unknown",
            "comment": "",
            "edits": {},
            **(decision or {}),
        }
        recommendation = state.get("recommendation") or {}
        if decision["decision"] == "edit" and decision.get("edits"):
            recommendation = {**recommendation, **decision["edits"]}
        return {
            "approval": decision,
            "recommendation": recommendation,
            "events": [_emit(
                tools, state, "approval", decision["decision"],
                f"Human gate: {decision['decision']} by {decision['approver']}"
                + (f" - {decision['comment']}" if decision.get("comment") else ""),
                approver=decision["approver"], decision=decision["decision"],
            )],
        }

    return approval


# --------------------------------------------------------------------------
# action layer / rejection
# --------------------------------------------------------------------------
def make_action_node(tools: AgentTools):
    def action(state: IncidentState) -> dict:
        recommendation = state.get("recommendation") or {}
        plan = dict(state.get("plan") or {})
        approval = state.get("approval") or {}

        # An inspection does not wait for a part: pull it to the next shift.
        if recommendation.get("action") in ("inspect_engine", "borescope_inspection"):
            start = 2
            while not is_production_hour(start):
                start += 1
            duration = int(math.ceil(config.COST_MODEL["maintenance_duration_hours"]))
            now = datetime.utcnow()
            plan.update({
                "start_hour": start,
                "end_hour": start + duration,
                "scheduled_start": (now + timedelta(hours=start)).isoformat(timespec="minutes"),
                "scheduled_end": (now + timedelta(hours=start + duration)).isoformat(timespec="minutes"),
                "lost_production_hours": round(production_hours_between(2, start + duration), 1),
                "adjusted_for_action": recommendation.get("action"),
            })

        payload = {
            "incident_id": state["incident_id"],
            "engine_id": int(state["engine_id"]),
            "part_id": recommendation.get("part_id"),
            "action": recommendation.get("action"),
            "priority": "AOG" if state.get("severity") == "critical" else "high",
            "status": "approved" if approval.get("decision") == "approve" else "edited",
            "scheduled_start": plan.get("scheduled_start"),
            "scheduled_end": plan.get("scheduled_end"),
            "crew_id": plan.get("crew_id"),
            "estimated_lost_hours": plan.get("lost_production_hours", 0.0),
            "estimated_cost": plan.get("lost_cost", 0.0),
            "citations": recommendation.get("citations", []),
            "diagnosis": {
                "top_fault": state.get("top_fault"),
                "claims": state.get("claims", []),
            },
            "approval": approval,
        }
        work_order, error = tools.create_cmms_work_order(payload)
        if work_order is None:
            return {
                "work_order": {"error": error, "payload": payload},
                "events": [_emit(tools, state, "action", "failed",
                                 f"CMMS work order failed: {error}")],
                "errors": [f"cmms: {error}"],
            }

        if tools.store is not None:
            pending_id = state.get("pending_work_order_id")
            if pending_id:
                tools.store.update_work_order_status(
                    pending_id,
                    "scheduled" if work_order.get("scheduled_start") else "approved",
                    payload={"cmms_work_order_id": work_order["work_order_id"],
                             "approval": approval, "plan": plan},
                )
            tools.store.add_approval(
                work_order["work_order_id"],
                approval.get("decision", "approve"),
                approval.get("approver", "unknown"),
                approval.get("comment", ""),
            )

        return {
            "work_order": work_order,
            "events": [_emit(
                tools, state, "action", "work_order_created",
                f"CMMS work order {work_order['work_order_id']} "
                f"({work_order['status']}) for {work_order['action']} "
                f"on engine {work_order['engine_id']}",
                work_order_id=work_order["work_order_id"],
                work_order_status=work_order["status"],
                part_id=work_order.get("part_id"),
                scheduled_start=work_order.get("scheduled_start"),
            )],
        }

    return action


def make_rejected_node(tools: AgentTools):
    def rejected(state: IncidentState) -> dict:
        approval = state.get("approval") or {}
        if tools.store is not None:
            pending_id = state.get("pending_work_order_id")
            if pending_id:
                tools.store.update_work_order_status(pending_id, "rejected",
                                                     payload={"approval": approval})
                tools.store.add_approval(
                    pending_id, "reject", approval.get("approver", "unknown"),
                    approval.get("comment", ""),
                )
        return {
            "events": [_emit(tools, state, "action", "rejected",
                             "Work order rejected at the human gate; no CMMS action taken")],
        }

    return rejected
