import sqlite3

import pytest

from nba_sim.calibrate import update
from nba_sim.config import dump, stamp
from nba_sim.db import connect, lock, one, put
from nba_sim.engine.montecarlo import simulate
from nba_sim.parameters import initial, register
from nba_sim.pipeline import locked_samples, postgame, pregame


def test_lock_and_postgame(average):
    db = connect(":memory:")
    day = "2026-12-01"
    at = stamp(day + "T16:00Z")
    tip = stamp(day + "T22:30Z")
    end = stamp("2026-12-02T01:00Z")
    put(db, "games", at, game_id="1", day=day, tip_utc=tip, home="BOS", away="NYK", status="scheduled")
    v = register(db, initial(), at, "test")
    m, _ = simulate(average, v, "main", {}, 100, False)
    args = dict(game_id="1", model_version=v, created_at=at, pure=dump(m))
    for r in ["main", "refresh"]:
        put(db, "predictions", at, run_type=r, **args)
    assert pregame(db, day, now=at) == 0
    lock(db, tip)
    assert one(db, "select sum(locked) n from predictions")["n"] == 2
    with pytest.raises(sqlite3.IntegrityError):
        db.execute("update predictions set locked=0")
    with pytest.raises(sqlite3.IntegrityError):
        db.execute("delete from predictions")
    db.execute("update games set status='final',ended_at=?", (end,))
    put(
        db,
        "results",
        end,
        game_id="1",
        hp=104,
        ap=102,
        stats=dump({"BOS": m["stats"], "NYK": m["stats"]}),
    )
    assert postgame(db, day, end)
    assert not postgame(db, day, end)
    assert one(db, "select count(*) n from calibration_runs")["n"] == 1
    assert locked_samples(db, day, end)[0]["run_type"] == "refresh"
    assert len(locked_samples(db, day, end, "main")) == 1
    with pytest.raises(ValueError):
        update(initial(), [{"locked": False}], day)


def test_late_prediction_fails():
    db = connect(":memory:")
    now = stamp()
    put(db, "games", now, game_id="1", day=now[:10], tip_utc=now, status="scheduled")
    with pytest.raises(sqlite3.IntegrityError):
        put(db, "predictions", now, game_id="1", created_at=now, run_type="main")
