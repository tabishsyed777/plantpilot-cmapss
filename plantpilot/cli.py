"""PlantPilot command line interface."""

from __future__ import annotations

import argparse
import json
import threading
import time
from pathlib import Path

from . import config


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------
def _money(value: float) -> str:
    return f"${value:,.0f}"


def _print_events(state: dict) -> None:
    for ev in state.get("events", []):
        print(f"  [{ev['agent']:<10}] {ev['status']:<18} {ev['summary']}")


def _print_claims(state: dict) -> None:
    claims = state.get("claims") or []
    if not claims:
        return
    print("  claims and citations:")
    for claim in claims:
        cites = ", ".join(claim.get("citations") or []) or "NO CITATION"
        print(f"   - {claim['claim']} -> {cites}")


def _print_work_order(state: dict) -> None:
    work_order = state.get("work_order") or {}
    if not work_order or "error" in work_order:
        print("  work order: none")
        return
    print(
        f"  work order {work_order['work_order_id']}: {work_order['action']} "
        f"{work_order.get('part_id') or ''} on engine {work_order['engine_id']} "
        f"| status {work_order['status']} | start {work_order.get('scheduled_start')}"
    )


# --------------------------------------------------------------------------
# commands
# --------------------------------------------------------------------------
def cmd_info(args) -> int:
    from .data import informative_sensors, load_subset

    data = load_subset()
    print(f"C-MAPSS {data.subset}: {data.train['unit'].nunique()} train engines, "
          f"{data.test['unit'].nunique()} test engines")
    print(f"  train rows {len(data.train)}, test rows {len(data.test)}")
    print(f"  informative sensors: {', '.join(informative_sensors(data.train))}")
    print("\nArtifacts:")
    for label, path in [("RUL model", config.RUL_MODEL_PATH),
                       ("drift model", config.DRIFT_MODEL_PATH),
                       ("RAG index", config.RAG_DIR / "chunks.json"),
                       ("eval report", config.EVAL_REPORT_PATH)]:
        print(f"  {label:<12} {'OK' if Path(path).exists() else 'missing'}  {path}")
    if (config.RAG_DIR / "chunks.json").exists():
        from .rag import KnowledgeBase

        print(f"\nKnowledge base: {KnowledgeBase.load().stats()}")
    return 0


def cmd_train(args) -> int:
    from .data import load_subset
    from .drift import fit_drift_model
    from .rag import KnowledgeBase
    from .training import train_rul_model

    data = load_subset()
    _, report = train_rul_model(data)
    train_df = data.train[data.train["unit"].isin(report.train_units)]
    drift = fit_drift_model(train_df, report.sensors)
    drift.save()
    kb = KnowledgeBase.build()
    print(f"trained RUL model on {len(report.train_units)} engines, "
          f"held out {len(report.holdout_units)}")
    print(f"  official test : RMSE {report.metrics_test.rmse:.2f} | "
          f"MAE {report.metrics_test.mae:.2f} | NASA score {report.metrics_test.nasa_score:.1f}")
    print(f"  held-out traj : RMSE {report.metrics_holdout_trajectory.rmse:.2f} | "
          f"MAE {report.metrics_holdout_trajectory.mae:.2f}")
    print(f"saved model -> {config.RUL_MODEL_PATH}")
    print(f"saved drift -> {config.DRIFT_MODEL_PATH}")
    print(f"built knowledge base -> {kb.stats()}")
    return 0


def cmd_rag(args) -> int:
    from .rag import KnowledgeBase

    kb = KnowledgeBase.load_or_build()
    if args.query:
        for result in kb.search(args.query, k=args.k):
            print(f"[{result.score:.4f}] {result.citation}  ({result.chunk_id})")
            print(f"   {result.text[:220].replace(chr(10), ' ')}...")
    else:
        print(json.dumps(kb.stats(), indent=2))
        for doc in kb.documents:
            print(f"  {doc.doc_id:<18} {doc.source_type:<16} {doc.title}")
    return 0


def cmd_replay(args) -> int:
    from .injection import InjectionConfig
    from .runtime import build_runtime

    runtime = build_runtime(
        injection=InjectionConfig() if args.inject else None,
        use_http=args.http,
    )
    engines = runtime.holdout[:args.engines]
    for engine_id in engines:
        failure = int(runtime.data.train[runtime.data.train["unit"] == engine_id]["cycle"].max())
        incidents = runtime.replay_engine(engine_id, inject=args.inject)
        print(f"engine {engine_id:>3} (run-to-failure {failure} cycles): {len(incidents)} incident(s)")
        for incident in incidents:
            print(f"   cycle {incident.cycle:>3} | true RUL {max(0, failure - incident.cycle):>3} | "
                  f"pred {incident.rul_pred:>5.1f} | {incident.severity:<8} | {'; '.join(incident.reasons)}")
    if runtime.injector:
        print("\ninjection:", runtime.injector.summary())
    return 0


def cmd_demo(args) -> int:
    from .injection import InjectionConfig
    from .runtime import build_runtime

    runtime = build_runtime(
        injection=InjectionConfig() if args.inject else None,
        use_http=args.http,
    )
    engines = runtime.holdout[:args.engines]
    print(f"PlantPilot demo - replaying {len(engines)} held-out engines "
          f"{'with fault injection' if args.inject else ''}\n")
    handled = 0
    for engine_id in engines:
        failure = int(runtime.data.train[runtime.data.train["unit"] == engine_id]["cycle"].max())
        incidents = runtime.replay_engine(engine_id, inject=args.inject, stop_after_first=True)
        if not incidents:
            print(f"engine {engine_id}: no incident")
            continue
        incident = incidents[0]
        print(f"engine {engine_id} (fails at cycle {failure}) - {incident.incident_id} "
              f"at cycle {incident.cycle}: {'; '.join(incident.reasons)}")
        result = runtime.handle_incident(incident, auto_approve=None if args.manual else True)
        if args.manual and result["status"] == "pending_approval":
            payload = result.get("interrupt") or {}
            recommendation = payload.get("work_order") or {}
            policy = payload.get("policy") or {}
            print(f"  APPROVAL REQUIRED: {recommendation.get('action')} "
                  f"{recommendation.get('part_id')} | allowed={policy.get('allowed')} "
                  f"| violations={len(policy.get('violations', []))}")
            answer = input("  decision [a]pprove / [r]eject / [e]dit: ").strip().lower()
            if answer.startswith("r"):
                decision = {"decision": "reject", "approver": "cli-operator",
                            "comment": "rejected via CLI"}
            elif answer.startswith("e"):
                allowed = sorted(config.ALLOWED_ACTIONS)
                print(f"  allowed actions: {allowed}")
                new_action = input("  new action: ").strip()
                decision = {"decision": "edit", "approver": "cli-operator",
                            "comment": "edited via CLI", "edits": {"action": new_action}}
            else:
                decision = {"decision": "approve", "approver": "cli-operator",
                            "comment": "approved via CLI"}
            result = runtime.graph.resume(result["thread_id"], decision)
        state = result["state"]
        _print_events(state)
        _print_claims(state)
        _print_work_order(state)
        handled += 1
        print()
    if runtime.injector:
        print("injection:", runtime.injector.summary())
    print(f"handled {handled} incident(s)")
    return 0


def cmd_eval(args) -> int:
    from .evaluation import evaluate, write_report
    from .runtime import build_runtime

    runtime = build_runtime()
    report = evaluate(runtime, limit_engines=args.limit, run_agents=not args.no_agents)
    json_path, md_path = write_report(report)

    d = report["detection"]
    a = report["agents"]
    c = report["cost"]
    r = report["rul_model"]
    print(f"\nPlantPilot evaluation - {report['subset']} "
          f"({report['engines_evaluated']} held-out engines)")
    print(f"  RUL model     official test RMSE {r['official_test']['rmse']:.2f} | "
          f"NASA score {r['official_test']['nasa_score']:.1f} | "
          f"first-alert RMSE {r['first_alert_rmse']}")
    print(f"  Detection     {d['engines_with_incident']}/{d['engines']} engines | "
          f"{d['incidents_total']} incidents | false alarms {d['false_alarms']} "
          f"({d['false_alarm_rate']:.1%}) | lead mean {d['mean_lead_time']} cycles "
          f"(median {d['median_lead_time']}, min {d['min_lead_time']}, max {d['max_lead_time']})")
    print(f"  Agents        {a['incidents_processed']} incidents | "
          f"citation validity {a['citation_validity']:.1%} "
          f"({a['valid_citations']}/{a['citations']}) | "
          f"policy violations {a['policy_violations']} | "
          f"work orders {a['work_orders_created']} | approvals {a['approvals']}")
    print(f"  Downtime      predictive {_money(c['predictive_cost'])} vs "
          f"fixed-interval {_money(c['fixed_interval_cost'])} "
          f"-> saves {_money(c['savings'])} ({c['savings_pct']}%)")
    print(f"  Reports       {json_path}\n                {md_path}")
    return 0


def cmd_adapter_demo(args) -> int:
    from .adapter import TASK_HANDLE_INCIDENT, PlantPilotAdapter, TaskRegistry, grade_state_diff
    from .injection import InjectionConfig
    from .runtime import build_runtime

    runtime = build_runtime(
        injection=InjectionConfig() if args.inject else None,
        use_http=args.http,
    )
    engine_id = args.engine or runtime.holdout[0]
    incidents = runtime.replay_engine(engine_id, inject=args.inject, stop_after_first=True)
    if not incidents:
        print("no incident produced")
        return 1
    incident = incidents[0]
    adapter = PlantPilotAdapter(runtime)
    registry = TaskRegistry()
    adapter.register(registry)
    print("registered tasks:")
    for spec in registry.list():
        print(f"  - {spec['name']}: {spec['description']}")

    output = registry.invoke(TASK_HANDLE_INCIDENT, {
        "incident_id": incident.incident_id,
        "engine_id": incident.engine_id,
        "cycle": incident.cycle,
        "rul_pred": incident.rul_pred,
        "severity": incident.severity,
        "drifted_sensors": incident.drifted_sensors,
        "anomaly_score": incident.anomaly_score,
        "sensor_window": incident.window,
        "auto_approve": True,
    })
    diff = output["state_diff"]
    print("\nCMMS state diff:")
    for order in diff["created"].values():
        print(f"  + {order['work_order_id']} | engine {order['engine_id']} | "
              f"{order['action']} {order['part_id']} | {order['status']} | "
              f"start {order['scheduled_start']}")
        print(f"    citations: {', '.join(order['citations'])}")
        print(f"    approval : {(order.get('approval') or {}).get('approver')} "
              f"({(order.get('approval') or {}).get('decision')})")
    for work_order_id, changes in diff["updated"].items():
        print(f"  ~ {work_order_id}: {list(changes)}")
    grade = grade_state_diff(diff, {
        "engine_id": engine_id,
        "allowed_actions": config.ALLOWED_ACTIONS,
        "requires_approval": True,
    })
    print("\ngrade:", json.dumps(grade.as_dict(), indent=2))
    if runtime.injector:
        print("injection:", runtime.injector.summary())
    return 0


def cmd_serve(args) -> int:
    import uvicorn

    from .services.cmms_api import create_cmms_app
    from .services.inventory_api import create_inventory_app

    configs = [
        uvicorn.Config(create_inventory_app(), host="127.0.0.1",
                       port=args.inventory_port, log_level="warning"),
        uvicorn.Config(create_cmms_app(), host="127.0.0.1",
                       port=args.cmms_port, log_level="warning"),
    ]
    servers = [uvicorn.Server(c) for c in configs]
    threads = [threading.Thread(target=s.run, daemon=True) for s in servers]
    for thread in threads:
        thread.start()
    print(f"Inventory API: http://127.0.0.1:{args.inventory_port}")
    print(f"CMMS API     : http://127.0.0.1:{args.cmms_port}")
    print("Ctrl-C to stop")
    try:
        while any(thread.is_alive() for thread in threads):
            time.sleep(1)
    except KeyboardInterrupt:
        for server in servers:
            server.should_exit = True
        for thread in threads:
            thread.join(timeout=5)
    return 0


# --------------------------------------------------------------------------
# parser
# --------------------------------------------------------------------------
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="plantpilot",
        description="Predictive-maintenance agents for turbofan engines (NASA C-MAPSS).",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("info", help="dataset and artifact status")
    p.set_defaults(func=cmd_info)

    p = sub.add_parser("train", help="train RUL + drift models and build the RAG index")
    p.set_defaults(func=cmd_train)

    p = sub.add_parser("rag", help="inspect or query the knowledge base")
    p.add_argument("--query", "-q", default=None)
    p.add_argument("--k", type=int, default=5)
    p.set_defaults(func=cmd_rag)

    p = sub.add_parser("replay", help="replay held-out engines through detection")
    p.add_argument("--engines", type=int, default=5)
    p.add_argument("--inject", action="store_true", help="enable failure injection")
    p.add_argument("--http", action="store_true", help="use the FastAPI mock services")
    p.set_defaults(func=cmd_replay)

    p = sub.add_parser("demo", help="replay and run the agent graph on incidents")
    p.add_argument("--engines", type=int, default=5)
    p.add_argument("--manual", action="store_true", help="approve incidents interactively")
    p.add_argument("--inject", action="store_true", help="enable failure injection")
    p.add_argument("--http", action="store_true", help="use the FastAPI mock services")
    p.set_defaults(func=cmd_demo)

    p = sub.add_parser("eval", help="held-out evaluation and baseline comparison")
    p.add_argument("--limit", type=int, default=None, help="limit engines (debug)")
    p.add_argument("--no-agents", action="store_true", help="detection only")
    p.set_defaults(func=cmd_eval)

    p = sub.add_parser("adapter-demo", help="register and grade the handle_incident task")
    p.add_argument("--engine", type=int, default=None)
    p.add_argument("--inject", action="store_true")
    p.add_argument("--http", action="store_true")
    p.set_defaults(func=cmd_adapter_demo)

    p = sub.add_parser("serve", help="run the mock inventory and CMMS APIs")
    p.add_argument("--inventory-port", type=int, default=8010)
    p.add_argument("--cmms-port", type=int, default=8011)
    p.set_defaults(func=cmd_serve)
    return parser


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
