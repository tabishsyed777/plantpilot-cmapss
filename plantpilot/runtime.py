"""Composition root: wires data, models, services, tools and the agent graph."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .agents import AgentTools, IncidentGraph
from .data import CMAPSSData, engine_frames, holdout_units, load_subset
from .detect import Incident
from .drift import DriftModel
from .injection import FaultInjector, InjectionConfig
from .model import RULModel
from .pipeline import DetectionPipeline
from .rag import KnowledgeBase
from .replay import ReplaySimulator
from .services import CMMSService, InventoryService
from .store import Store


@dataclass
class Runtime:
    data: CMAPSSData
    model: RULModel
    drift: DriftModel
    kb: KnowledgeBase
    store: Store
    inventory: InventoryService
    cmms: CMMSService
    tools: AgentTools
    graph: IncidentGraph
    pipeline: DetectionPipeline
    holdout: list[int]
    injector: FaultInjector | None = None

    def engine_frames(self) -> dict:
        return engine_frames(self.data.train)

    def replay_engine(self, engine_id: int, inject: bool = False,
                      max_cycles: int | None = None,
                      stop_after_first: bool = False) -> list[Incident]:
        frame = self.engine_frames()[engine_id]
        injector = self.injector if inject else None
        simulator = ReplaySimulator(
            {engine_id: frame},
            drop_fn=injector.should_drop if injector else None,
            max_cycles=max_cycles,
        )
        incidents: list[Incident] = []
        # fresh per-engine pipeline: replaying the same engine twice must not be
        # suppressed by the previous run's cooldown state
        pipeline = DetectionPipeline(self.model, self.drift)
        pipeline.prime(engine_id, frame)
        for message in simulator.messages():
            incident = pipeline.process(message)
            if incident is not None:
                incidents.append(incident)
                if stop_after_first:
                    break
        return incidents

    def handle_incident(self, incident, auto_approve: bool | None = True,
                        approver: str = "auto-policy") -> dict:
        return self.graph.run(incident, auto_approve=auto_approve, approver=approver)


def build_runtime(db_path: str | Path | None = None,
                  injection: InjectionConfig | None = None,
                  kb: KnowledgeBase | None = None,
                  use_http: bool = False,
                  inventory_url: str = "http://127.0.0.1:8010",
                  cmms_url: str = "http://127.0.0.1:8011") -> Runtime:
    data = load_subset()
    model = RULModel.load()
    drift = DriftModel.load()
    knowledge = kb or KnowledgeBase.load_or_build()
    store = Store(db_path if db_path is not None else ":memory:")
    if use_http:
        from .services.clients import CMMSClient, InventoryClient

        inventory = InventoryClient(inventory_url)
        cmms = CMMSClient(cmms_url)
    else:
        inventory = InventoryService()
        cmms = CMMSService()
    injector = FaultInjector(injection) if injection is not None else None
    if injector is not None:
        injector.apply_inventory_faults(inventory)
    tools = AgentTools(
        kb=knowledge, inventory=inventory, cmms=cmms, store=store, injector=injector
    )
    graph = IncidentGraph(tools)
    pipeline = DetectionPipeline(model, drift)
    _, holdout = holdout_units(data.units)
    return Runtime(
        data=data, model=model, drift=drift, kb=knowledge, store=store,
        inventory=inventory, cmms=cmms, tools=tools, graph=graph,
        pipeline=pipeline, holdout=holdout, injector=injector,
    )
