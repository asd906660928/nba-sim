import numpy as np

from nba_sim.config import stamp
from nba_sim.db import connect, put
from nba_sim.engine.montecarlo import simulate
from nba_sim.market import anchor, implied, probabilities, snapshots, weight
from nba_sim.parameters import initial


def test_anchor_full(average):
    p = initial()
    pure, x = simulate(average, "1", "main", p, details=False)
    start = dict(spread=4.5, total=216.0)
    b = anchor(average, "1", p, pure, start, start, "main", details=False)
    assert b["converged"]
    assert b["trace"][0]["n"] == 1000 and b["n"] == 5000
    assert abs(b["margin"] - (0.35 * pure["margin"] - 0.65 * 4.5)) <= 0.2
    assert abs(b["total"] - (0.35 * pure["total"] + 0.65 * 216)) <= 0.2


def test_clip_and_push():
    assert weight([1], [10000]) == (1 + 60 * 0.35) / 61
    assert weight([1], [-20]) == 60 * 0.35 / 61
    assert weight([1] * 2000, [2] * 2000) == 0.8
    assert weight([1] * 2000, [-1] * 2000) == 0.05
    assert implied(dict(home_ml=-110, away_ml=-110)) == 0.5
    assert probabilities(np.array([[110, 108]]), dict(spread=-2, total=218)) == dict(cover=0.5, over=0.5)


def test_archive_quotes_are_never_features():
    db = connect(":memory:")
    tip = stamp("2026-12-20T21:00Z")
    after = stamp("2026-12-20T23:00Z")
    g = dict(game_id="1", day=tip[:10], tip_utc=tip)
    put(db, "games", tip, **g)
    put(db, "line_snapshots", after, game_id="1", kind="open", spread=4, source="DraftKings")
    assert snapshots(db, g, after) == ({}, {})
