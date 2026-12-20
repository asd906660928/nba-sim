from nba_sim.config import dump, stamp
from nba_sim.db import connect, put
from nba_sim.features import build
from nba_sim.features.referees import crew
from nba_sim.features.rotation import probability


def test_future_does_not_change_features():
    db = connect(":memory:")
    at = stamp("2026-11-04T18:00Z")
    before = build(db, at)
    for gid, d, t in (("future", "2026-11-05", at), ("late", "2026-11-02", stamp("2026-11-06T12:00Z"))):
        put(
            db,
            "games",
            t,
            game_id=gid,
            day=d,
            tip_utc=stamp(d + "T10:00Z"),
            ended_at=stamp(d + "T15:00Z"),
            status="final",
        )
        put(db, "results", t, game_id=gid, stats="invalid")
        put(db, "shots", t, game_id=gid, seq=1, zone=13)
        put(db, "player_games", t, game_id=gid, pid="1", team="BOS")
        put(db, "referee_assignments", t, game_id=gid, chief="A", source="box")
        put(db, "stints", t, game_id=gid, start=0)
    put(db, "rosters", t, team="BOS", pid="3")
    put(db, "injury_snapshots", t, team="BOS", pid="1", name="Late")
    assert dump(build(db, at)) == dump(before)


def test_default_crew_and_out():
    assert all(x == 1 for x in crew({}, [], stamp()).values())
    assert probability("Out", stamp()) == 0
