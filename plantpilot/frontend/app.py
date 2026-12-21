"""PlantPilot dashboard (Streamlit).

Run with:  make ui   (or streamlit run plantpilot/frontend/app.py)

Tabs:
  Fleet            live engine cards from a replay (optionally animated)
  Incident timeline  each agent step, claims and citations
  Approval queue   pending work orders: approve / edit / reject (LangGraph gate)
  Scorecard        evaluation metrics + baseline comparison
"""

from __future__ import annotations

import json
from pathlib import Path

import streamlit as st

from plantpilot import config
from plantpilot.agents import auto_decision
from plantpilot.evaluation import evaluate, write_report
from plantpilot.injection import InjectionConfig
from plantpilot.pipeline import DetectionPipeline
from plantpilot.replay import ReplaySimulator
from plantpilot.runtime import Runtime, build_runtime
from plantpilot.training import rul_health_band

st.set_page_config(page_title="PlantPilot", page_icon="✈️", layout="wide")

HEALTH_COLORS = {
    "healthy": ("#0d3b1e", "#4ade80"),
    "warning": ("#3b2a0d", "#fbbf24"),
    "critical": ("#3b0d0d", "#f87171"),
}


# --------------------------------------------------------------------------
# resources and helpers
# --------------------------------------------------------------------------
@st.cache_resource(show_spinner="Loading engines and models...")
def get_runtime(inject: bool = False) -> Runtime:
    return build_runtime(injection=InjectionConfig() if inject else None)


def project(state: dict) -> dict:
    """Compact, session-safe projection of a full graph state."""
    keys = ("events", "claims", "top_fault", "recommendation", "policy", "plan",
            "approval", "work_order", "part_note", "fault_modes", "retrieved")
    projected = {key: state.get(key) for key in keys}
    if projected["retrieved"]:
        projected["retrieved"] = [
            {k: chunk.get(k) for k in ("chunk_id", "citation", "doc_id", "section", "score")}
            for chunk in projected["retrieved"]
        ]
    return projected


def render_card(engine_id: int, state: dict, failure_cycle: int) -> str:
    rul = max(0.0, float(state.get("rul", 0.0)))
    health = rul_health_band(rul)
    background, foreground = HEALTH_COLORS[health]
    drifted = state.get("drifted") or []
    drift_txt = f" · drift {', '.join(drifted[:3])}" if drifted else ""
    return f"""
    <div style="border:1px solid {foreground}44;border-radius:14px;padding:14px;
                background:{background};min-height:132px">
      <div style="font-size:0.72rem;letter-spacing:.08em;color:#9ca3af">ENGINE {engine_id}</div>
      <div style="font-size:1.9rem;font-weight:700;color:{foreground};line-height:1.2">
        RUL {rul:.0f}
      </div>
      <div style="font-size:0.8rem;font-weight:600;color:{foreground}">{health.upper()}</div>
      <div style="font-size:0.72rem;color:#9ca3af;margin-top:6px">
        cycle {state.get('cycles', 0)} / {failure_cycle} · {state.get('incidents', 0)} incident(s)
        {drift_txt}
      </div>
    </div>
    """


def run_fleet(n_engines: int, inject: bool, animate: bool, speed: float) -> None:
    runtime = get_runtime(inject)
    frames = runtime.engine_frames()
    engine_ids = runtime.holdout[:n_engines]
    pipelines = {eid: DetectionPipeline(runtime.model, runtime.drift) for eid in engine_ids}
    for eid in engine_ids:
        pipelines[eid].prime(eid, frames[eid])

    card_columns = st.columns(len(engine_ids))
    placeholders = {eid: card_columns[i].empty() for i, eid in enumerate(engine_ids)}
    incident_rows: list[dict] = []
    incidents = []
    ticks = {eid: 0 for eid in engine_ids}

    simulator = ReplaySimulator(
        {eid: frames[eid] for eid in engine_ids},
        speed=speed if animate else 0.0,
        drop_fn=runtime.injector.should_drop if (inject and runtime.injector) else None,
    )
    for message in simulator.messages():
        pipeline = pipelines[message.engine_id]
        incident = pipeline.process(message)
        ticks[message.engine_id] += 1
        if incident is not None:
            incidents.append(incident)
            incident_rows.append(incident.as_dict())
        if animate and ticks[message.engine_id] % 5 == 0:
            state = pipeline.state()[message.engine_id]
            failure = int(frames[message.engine_id]["cycle"].max())
            placeholders[message.engine_id].markdown(
                render_card(message.engine_id, state, failure), unsafe_allow_html=True
            )

    cards = []
    for eid in engine_ids:
        state = pipelines[eid].state()[eid]
        failure = int(frames[eid]["cycle"].max())
        placeholders[eid].markdown(render_card(eid, state, failure), unsafe_allow_html=True)
        cards.append({"engine_id": eid, "failure_cycle": failure, **state})

    st.session_state["cards"] = cards
    st.session_state["incidents"] = incidents
    st.session_state["incident_rows"] = incident_rows
    st.session_state["agent_runs"] = []
    if runtime.injector:
        st.session_state["injection_summary"] = runtime.injector.summary()


def run_agents(inject: bool = False) -> None:
    runtime = get_runtime(inject)
    runs = []
    seen: set[int] = set()
    for incident in st.session_state.get("incidents", []):
        if incident.engine_id in seen:
            continue
        seen.add(incident.engine_id)
        out = runtime.handle_incident(incident, auto_approve=None)
        runs.append({
            "incident": incident.as_dict(),
            "thread_id": out["thread_id"],
            "status": out["status"],
            "interrupt": out.get("interrupt"),
            "state": project(out["state"]),
            "inject": inject,
        })
    st.session_state["agent_runs"] = runs


def resume_run(run: dict, decision: dict) -> None:
    runtime = get_runtime(run.get("inject", False))
    out = runtime.graph.resume(run["thread_id"], decision)
    run["status"] = out["status"]
    run["interrupt"] = out.get("interrupt")
    run["state"] = project(out["state"])


# --------------------------------------------------------------------------
# sidebar
# --------------------------------------------------------------------------
st.title("✈️ PlantPilot")
st.caption("Predictive-maintenance agents for turbofan engines · NASA C-MAPSS FD001 · "
           "LangGraph · OR-Tools · hybrid RAG")

with st.sidebar:
    st.header("Controls")
    n_engines = st.slider("Engines", 1, 10, 5)
    inject = st.toggle("Fault injection", value=False,
                       help="Drop sensor messages, delay/flake tools, force a part out of stock")
    animate = st.toggle("Animate replay", value=False)
    speed = st.slider("Replay speed (x)", 1.0, 50.0, 20.0, disabled=not animate)
    if st.button("▶ Run replay", use_container_width=True, type="primary"):
        with st.spinner("Replaying engines..."):
            run_fleet(n_engines, inject, animate, speed)
    if st.button("🤖 Run agents on incidents", use_container_width=True):
        with st.spinner("Running monitor → diagnosis → parts → planner → safety → approval..."):
            run_agents()
        st.success("Agent runs ready - see the Approval queue tab.")
    st.divider()
    st.markdown("**Fault scenario**")
    if st.button("💥 Launch injected scenario", use_container_width=True):
        with st.spinner("Replaying with dropped messages, flaky tools and a missing part..."):
            run_fleet(3, True, False, 0.0)
            run_agents(inject=True)
        for run in st.session_state["agent_runs"]:
            if run["status"] == "pending_approval" and run["interrupt"]:
                resume_run(run, auto_decision(run["interrupt"], approve=True))
        st.success("Scenario complete - check the timeline for retries and part substitution.")
    st.divider()
    st.caption(f"RUL alert threshold: {config.RUL_ALERT_THRESHOLD} cycles")
    st.caption("Fixed-interval baseline: "
               f"{config.COST_MODEL['fixed_interval_cycles']} cycles")

# --------------------------------------------------------------------------
# tabs
# --------------------------------------------------------------------------
fleet_tab, timeline_tab, approval_tab, scorecard_tab = st.tabs(
    ["Fleet", "Incident timeline", "Approval queue", "Scorecard"]
)

with fleet_tab:
    cards = st.session_state.get("cards")
    if not cards:
        st.info("Press **Run replay** in the sidebar to stream held-out engines.")
    else:
        cols = st.columns(len(cards))
        for col, card in zip(cols, cards):
            col.markdown(render_card(card["engine_id"], card, card["failure_cycle"]),
                         unsafe_allow_html=True)
        st.subheader("Incidents")
        rows = st.session_state.get("incident_rows", [])
        if rows:
            st.dataframe(rows, use_container_width=True, hide_index=True)
        else:
            st.write("No incidents raised.")
        if st.session_state.get("injection_summary"):
            st.warning("Injection active: " + json.dumps(st.session_state["injection_summary"]))

with timeline_tab:
    runs = st.session_state.get("agent_runs") or []
    if not runs:
        st.info("Run agents on incidents first (sidebar).")
    for run in runs:
        incident = run["incident"]
        state = run["state"]
        header = (f"{incident['incident_id']} · engine {incident['engine_id']} · "
                  f"cycle {incident['cycle']} · {run['status']}")
        with st.expander(header, expanded=False):
            st.markdown(f"**Why:** {'; '.join(incident.get('reasons', []))}")
            for event in state.get("events") or []:
                icon = {"incident_opened": "🟡", "ranked": "🧠", "available": "📦",
                        "unavailable": "📦", "scheduled": "🗓️", "fallback": "🗓️",
                        "allowed": "🛡️", "blocked": "⛔", "approve": "✅",
                        "reject": "❌", "edit": "✏️", "work_order_created": "🧾",
                        "rejected": "❌", "failed": "💥"}.get(event["status"], "•")
                st.markdown(f"{icon} **{event['agent']}** · {event['status']} - {event['summary']}")
            claims = state.get("claims") or []
            if claims:
                st.markdown("**Claims & citations**")
                for claim in claims:
                    citations = ", ".join(claim.get("citations") or []) or "⚠️ NO CITATION"
                    st.markdown(f"- {claim['claim']} → `{citations}`")
            if state.get("part_note"):
                st.info(state["part_note"])
            if state.get("work_order") and state["work_order"].get("work_order_id"):
                work_order = state["work_order"]
                st.success(f"Work order {work_order['work_order_id']} · {work_order['status']} · "
                           f"{work_order['action']} {work_order.get('part_id') or ''} · "
                           f"start {work_order.get('scheduled_start')}")

with approval_tab:
    runs = st.session_state.get("agent_runs") or []
    pending = [r for r in runs if r["status"] == "pending_approval" and r.get("interrupt")]
    if not pending:
        st.info("No pending approvals. Run agents on incidents, or all were already decided.")
    for i, run in enumerate(pending):
        payload = run["interrupt"] or {}
        recommendation = payload.get("work_order") or {}
        policy = payload.get("policy") or {}
        plan = payload.get("plan") or {}
        with st.container(border=True):
            st.subheader(f"{run['incident']['incident_id']} · engine {run['incident']['engine_id']}")
            c1, c2, c3 = st.columns(3)
            c1.metric("Action", recommendation.get("action", "?"))
            c1.caption(f"part: {recommendation.get('part_id') or '-'}")
            c2.metric("RUL at alert", f"{recommendation.get('rul', 0):.0f}")
            c2.caption(f"severity: {recommendation.get('severity')}")
            c3.metric("Planned slot", f"+{plan.get('start_hour', 0)}h")
            c3.caption(f"crew {plan.get('crew_id', '-')} · lost {plan.get('lost_production_hours', 0)}h")
            st.markdown(
                f"Policy: **{'allowed' if policy.get('allowed') else 'blocked'}** · "
                f"approval required: **{policy.get('requires_approval')}** · "
                f"violations: {len(policy.get('violations', []))}"
            )
            st.markdown("Citations: " + ", ".join(f"`{c}`" for c in recommendation.get("citations", [])))
            comment = st.text_input("Comment", key=f"comment_{i}", value="Reviewed in dashboard")
            edit_action = st.selectbox(
                "Edit action (optional)", [""] + sorted(config.ALLOWED_ACTIONS),
                key=f"edit_action_{i}",
            )
            b1, b2, b3 = st.columns(3)
            if b1.button("✅ Approve", key=f"approve_{i}", use_container_width=True):
                resume_run(run, {"decision": "approve", "approver": "dashboard-operator",
                                 "comment": comment})
                st.rerun()
            if b2.button("❌ Reject", key=f"reject_{i}", use_container_width=True):
                resume_run(run, {"decision": "reject", "approver": "dashboard-operator",
                                 "comment": comment})
                st.rerun()
            if b3.button("✏️ Edit & approve", key=f"edit_{i}", use_container_width=True,
                         disabled=not edit_action):
                resume_run(run, {"decision": "edit", "approver": "dashboard-operator",
                                 "comment": comment, "edits": {"action": edit_action}})
                st.rerun()

with scorecard_tab:
    if config.EVAL_REPORT_PATH.exists():
        report = json.loads(Path(config.EVAL_REPORT_PATH).read_text())
        d, a, c = report["detection"], report["agents"], report["cost"]
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("RUL RMSE (test)", f"{report['rul_model']['official_test']['rmse']:.1f}")
        m2.metric("Mean lead time", f"{d['mean_lead_time']} cyc")
        m3.metric("Citation validity", f"{a['citation_validity']:.0%}")
        m4.metric("Policy violations", a["policy_violations"])
        st.subheader("Downtime cost vs fixed-interval baseline")
        b1, b2, b3 = st.columns(3)
        b1.metric("Predictive", f"${c['predictive_cost']:,.0f}")
        b2.metric("Fixed interval", f"${c['fixed_interval_cost']:,.0f}")
        b3.metric("Savings", f"${c['savings']:,.0f}", f"{c['savings_pct']}%")
        st.divider()
    else:
        st.info("No evaluation report yet - run the evaluation below or `make eval`.")
    if st.button("Run evaluation on 25 held-out engines"):
        with st.spinner("Evaluating detection, agents, citations, policy and cost..."):
            report = evaluate(get_runtime(False))
            write_report(report)
        st.rerun()
    st.caption(f"Knowledge base: {config.KB_DIR} · artifacts: {config.ARTIFACTS_DIR}")
