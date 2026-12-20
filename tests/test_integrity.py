from nba_sim.config import stamp
from nba_sim.db import connect, put
from nba_sim.features.history import history


def test_inconsistent_play_log_is_quarantined():
    db = connect(":memory:")
    now = stamp("2026-12-20T16:00Z")
    for i in ("1", "2"):
        put(
            db,
            "games",
            now,
            game_id=i,
            day="2026-12-19",
            tip_utc=stamp("2026-12-19T21:00Z"),
            ended_at=stamp("2026-12-20T00:00Z"),
            status="final",
            hp=105,
            ap=100,
        )
        put(db, "results", now, game_id=i, stats="{}")
        put(db, "stints", now, game_id=i, start=0, stop=2880, hp=105 if i == "1" else 103, ap=100)
    h = history(db, now)
    assert len(h.games) == 2
    assert [r["game_id"] for r in h.stints] == ["1"]
