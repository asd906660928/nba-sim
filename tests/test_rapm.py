from types import SimpleNamespace

from nba_sim.config import stamp
from nba_sim.db import connect
from nba_sim.features.rapm import fit_rapm
from nba_sim.fetch.tracking import sync_tracking


def test_directional_ridge():
    s = dict(home5="1,2,3,4,5", away5="6,7,8,9,10", start=0, stop=100, hposs=10, aposs=10, hp=14, ap=7)
    impact = fit_rapm(SimpleNamespace(stints=[s] * 8), stamp())
    assert impact["1"]["off"] > 0 and impact["1"]["defense"] > 0
    assert impact["6"]["off"] < 0 and impact["6"]["defense"] < 0


def test_tracking_optional(monkeypatch):
    db = connect(":memory:")
    monkeypatch.setenv("NBA_TRACKING", "1")
    feed = SimpleNamespace(get=lambda *a, **k: (None, stamp()))
    assert sync_tracking(db, feed, "2026-12-19") == 0
    feed.get = lambda *a, **k: (
        {"resultSets": [{"headers": ["TEAM_ABBREVIATION", "DRIVES"], "rowSet": [["GS", 44]]}]},
        stamp(),
    )
    assert sync_tracking(db, feed, "2026-12-19") == 1
    assert db.execute("select team from tracking").fetchone()[0] == "GSW"
