import json
from nba_sim.operations import audit
from nba_sim.db import connect, put
from nba_sim.config import stamp, shift


def test_three_scheduled_days():
    db = connect(":memory:")
    day = "2026-12-20"
    runs = []
    for i in (1, 2, 3):
        d = shift(day, -i)
        at = stamp(d + "T18:00Z")
        gid = str(i)
        put(db, "games", at, game_id=gid, tip_utc=stamp(d + "T23:00Z"), day=d, status="scheduled")
        for kind in ("main", "refresh"):
            put(db, "predictions", at, game_id=gid, created_at=at, locked=1, run_type=kind)
        put(db, "calibration_runs", at, day=d, n=1)
        for kind in ("main", "refresh", "postgame"):
            detail = json.dumps(
                dict(run_id=gid, event="schedule", ids=[gid], completed=1, calibrated=True)
            )
            put(db, "tasks", at, kind=kind, detail=detail, day=d)
        runs.append(dict(databaseId=gid, event="schedule", conclusion="success", createdAt=at))
    assert all(x["passed"] for x in audit(db, day, runs))
    runs[0]["event"] = "workflow_dispatch"
    assert not audit(db, day, runs)[-1]["passed"]
    runs[1]["conclusion"] = "failure"
    assert not audit(db, day, runs)[1]["passed"]
