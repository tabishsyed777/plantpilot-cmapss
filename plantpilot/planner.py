"""Maintenance scheduling with OR-Tools CP-SAT.

Given a set of maintenance jobs (each with a duration, an earliest start from
parts lead time, and a priority weight in $/hour of downtime) and a crew
roster with shifts, choose start times and crews that minimise weighted
downtime.  The model is time-indexed over a short horizon, which makes shift
calendars and crew capacity exact rather than approximate.
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass, field

from ortools.sat.python import cp_model

from . import config


@dataclass
class MaintenanceJob:
    job_id: str
    engine_id: int
    duration_hours: float = config.COST_MODEL["maintenance_duration_hours"]
    earliest_start_hour: float = 0.0       # from parts lead time / inspection
    priority_weight: float = config.COST_MODEL["lost_revenue_per_hour"]
    part_id: str | None = None
    description: str = ""


@dataclass
class ScheduledJob:
    job_id: str
    engine_id: int
    part_id: str | None
    crew_id: int
    start_hour: int
    end_hour: int
    wait_hours: float
    lost_production_hours: float
    lost_cost: float


@dataclass
class PlanResult:
    scheduled: list[ScheduledJob] = field(default_factory=list)
    unassigned: list[str] = field(default_factory=list)
    objective: float = 0.0
    status: str = "UNKNOWN"
    solve_seconds: float = 0.0

    def as_dict(self) -> dict:
        return {
            "scheduled": [
                {
                    "job_id": j.job_id, "engine_id": j.engine_id, "part_id": j.part_id,
                    "crew_id": j.crew_id, "start_hour": j.start_hour,
                    "end_hour": j.end_hour, "wait_hours": round(j.wait_hours, 1),
                    "lost_production_hours": round(j.lost_production_hours, 1),
                    "lost_cost": round(j.lost_cost, 2),
                }
                for j in self.scheduled
            ],
            "unassigned": self.unassigned,
            "objective": round(self.objective, 2),
            "status": self.status,
            "solve_seconds": round(self.solve_seconds, 3),
        }


# --------------------------------------------------------------------------
# Production calendar helpers (also used by the evaluation)
# --------------------------------------------------------------------------
def is_production_hour(hour: float) -> bool:
    """Fleet operates 06:00-22:00 local every day."""
    return 6 <= (hour % 24) < 22


def production_hours_between(start: float, end: float) -> float:
    """Number of operating hours in the half-open interval [start, end)."""
    if end <= start:
        return 0.0
    total = 0.0
    hour = math.floor(start)
    while hour < end:
        overlap = min(end, hour + 1) - max(start, hour)
        if overlap > 0 and is_production_hour(hour):
            total += overlap
        hour += 1
    return total


# --------------------------------------------------------------------------
# CP-SAT model
# --------------------------------------------------------------------------
def plan_maintenance(
    jobs: list[MaintenanceJob],
    horizon_hours: int = 72,
    crews: int = 2,
    shift_start: int = 6,
    shift_end: int = 22,
    max_seconds: float = 5.0,
    seed: int = 0,
) -> PlanResult:
    if not jobs:
        return PlanResult(status="EMPTY")

    model = cp_model.CpModel()
    x: dict[tuple[str, int, int], cp_model.IntVar] = {}
    start: dict[str, cp_model.IntVar] = {}
    job_by_id = {j.job_id: j for j in jobs}
    t0 = time.time()

    for job in jobs:
        duration = max(1, int(math.ceil(job.duration_hours)))
        earliest = max(0, int(math.ceil(job.earliest_start_hour)))
        latest = horizon_hours - duration
        starts: list[cp_model.IntVar] = []
        if latest < earliest:
            continue
        for t in range(earliest, latest + 1):
            for crew in range(crews):
                # every hour of the job must fall inside this crew's shift
                if all(shift_start <= (h % 24) < shift_end
                       for h in range(t, t + duration)):
                    var = model.NewBoolVar(f"x_{job.job_id}_{t}_{crew}")
                    x[(job.job_id, t, crew)] = var
                    starts.append(var)
        if not starts:
            continue
        model.Add(sum(starts) == 1)
        start_var = model.NewIntVar(earliest, latest, f"start_{job.job_id}")
        model.Add(start_var == sum(t * x[(job.job_id, t, crew)]
                                   for t in range(earliest, latest + 1)
                                   for crew in range(crews)
                                   if (job.job_id, t, crew) in x))
        start[job.job_id] = start_var

    # crew capacity: at most one job per crew per hour
    for crew in range(crews):
        by_hour: dict[int, list] = {hour: [] for hour in range(horizon_hours)}
        for (job_id, t, c), var in x.items():
            if c != crew:
                continue
            duration = max(1, int(math.ceil(job_by_id[job_id].duration_hours)))
            for hour in range(t, min(t + duration, horizon_hours)):
                by_hour[hour].append(var)
        for hour, variables in by_hour.items():
            if variables:
                model.Add(sum(variables) <= 1)

    # objective: weighted wait (downtime) from the earliest possible start
    objective_terms = []
    for job in jobs:
        if job.job_id not in start:
            continue
        wait = model.NewIntVar(0, horizon_hours, f"wait_{job.job_id}")
        model.Add(wait == start[job.job_id] - int(math.ceil(job.earliest_start_hour)))
        objective_terms.append(int(round(job.priority_weight)) * wait)
    model.Minimize(sum(objective_terms) if objective_terms else 0)

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = max_seconds
    solver.parameters.random_seed = seed
    solver.parameters.num_search_workers = 1
    status = solver.Solve(model)
    status_name = solver.StatusName(status)

    result = PlanResult(status=status_name, solve_seconds=time.time() - t0)
    if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        result.objective = float(solver.ObjectiveValue())
        assigned: dict[str, bool] = {}
        for (job_id, t, crew), var in x.items():
            if solver.BooleanValue(var):
                assigned[job_id] = True
                job = job_by_id[job_id]
                duration = max(1, int(math.ceil(job.duration_hours)))
                lost_hours = production_hours_between(
                    job.earliest_start_hour, t + duration
                )
                result.scheduled.append(
                    ScheduledJob(
                        job_id=job_id,
                        engine_id=job.engine_id,
                        part_id=job.part_id,
                        crew_id=crew,
                        start_hour=t,
                        end_hour=t + duration,
                        wait_hours=max(0.0, t - job.earliest_start_hour),
                        lost_production_hours=lost_hours,
                        lost_cost=lost_hours * job.priority_weight,
                    )
                )
        result.unassigned = [j.job_id for j in jobs if j.job_id not in assigned]
    else:
        result.unassigned = [j.job_id for j in jobs]

    result.scheduled.sort(key=lambda j: j.start_hour)
    return result
