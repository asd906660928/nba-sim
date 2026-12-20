from pathlib import Path

import pytest
import yaml

from nba_sim.config import stamp
from nba_sim.daily import plan
from nba_sim.db import connect, put
from nba_sim.state import pack, restore


def test_schedule():
    db = connect(":memory:")
    day = "2026-12-20"
    at = stamp(day + "T15:30Z")
    for gid, t in [("a", "21:00"), ("b", "23:00")]:
        put(
            db, "games", at, game_id=gid, day=day, tip_utc=stamp(day + "T" + t + "Z"), status="scheduled"
        )
    assert plan(db, at)["main"] == []
    put(db, "referee_assignments", at, game_id="a", source="official")
    assert plan(db, at)["main"] == ["a"]
    assert plan(db, day + "T18:00Z")["main"] == ["a", "b"]
    assert plan(db, day + "T20:00Z")["refresh"] == ["a"]
    assert plan(db, day + "T22:30Z")["refresh"] == ["b"]
    assert plan(db, day + "T22:31Z")["refresh"] == []
    db.execute("update games set status='final',ended_at=tip_utc")
    assert plan(db, "2026-12-21T05:20Z")["postgame"] == [day]
    put(db, "tasks", at, day=day, kind="postgame", detail="{}")
    assert plan(db, "2026-12-21T05:20Z")["postgame"] == []


def test_yaml():
    data = yaml.safe_load(Path(".github/workflows/daily.yml").read_text("utf8"))
    assert "deploy" in data["jobs"] and data["concurrency"]["cancel-in-progress"] is False


def test_release_allowlist(tmp_path):
    src = tmp_path / "sports.db"
    dst = tmp_path / "new.db"
    file = tmp_path / "state.gz"
    db = connect(src)
    pack(src, file)
    restore(dst, file)
    assert dst.exists()
    db.execute("create table user_bets(note text)")
    db.commit()
    with pytest.raises(ValueError):
        pack(src, file)
