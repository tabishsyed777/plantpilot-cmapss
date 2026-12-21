from plantpilot.planner import (
    MaintenanceJob,
    plan_maintenance,
    production_hours_between,
)


def test_production_calendar():
    assert production_hours_between(0, 24) == 16      # 06:00-22:00
    assert production_hours_between(6, 14) == 8
    assert production_hours_between(22, 30) == 0      # overnight
    assert production_hours_between(20, 26) == 2      # 20-22 only
    assert production_hours_between(10, 10) == 0


def test_schedule_respects_shifts_crews_and_earliest_start():
    jobs = [
        MaintenanceJob("A", 1, duration_hours=8, earliest_start_hour=0, priority_weight=8500),
        MaintenanceJob("B", 2, duration_hours=8, earliest_start_hour=0, priority_weight=8500),
        MaintenanceJob("C", 3, duration_hours=8, earliest_start_hour=1, priority_weight=8500),
    ]
    result = plan_maintenance(jobs, horizon_hours=48, crews=2)
    assert result.status in ("OPTIMAL", "FEASIBLE")
    assert len(result.scheduled) == 3
    assert result.unassigned == []

    for job in result.scheduled:
        for hour in range(job.start_hour, job.end_hour):
            assert 6 <= hour % 24 < 22, "scheduled outside a shift"
        spec = next(j for j in jobs if j.job_id == job.job_id)
        assert job.start_hour >= spec.earliest_start_hour

    for crew in (0, 1):
        spans = sorted((j.start_hour, j.end_hour) for j in result.scheduled
                       if j.crew_id == crew)
        for earlier, later in zip(spans, spans[1:]):
            assert earlier[1] <= later[0], "crew double-booked"


def test_priority_is_respected():
    urgent = MaintenanceJob("URGENT", 1, duration_hours=8, earliest_start_hour=0,
                            priority_weight=100_000)
    routine = MaintenanceJob("ROUTINE", 2, duration_hours=8, earliest_start_hour=0,
                             priority_weight=1_000)
    result = plan_maintenance([routine, urgent], horizon_hours=48, crews=1)
    starts = {j.job_id: j.start_hour for j in result.scheduled}
    assert starts["URGENT"] <= starts["ROUTINE"]


def test_empty_jobs():
    assert plan_maintenance([]).status == "EMPTY"
