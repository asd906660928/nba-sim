from copy import deepcopy

import numpy as np

from nba_sim.engine.game import prepare, seed_for
from nba_sim.engine.montecarlo import simulate
from nba_sim.engine.possession import batch, lineup


def test_availability_and_minutes(average):
    m = deepcopy(average)
    m["sides"][0]["players"][1]["available"] = 0.0
    m["sides"][0]["players"][2]["available"] = 0.5
    pack = prepare(m, {})
    x, b, q = batch(1756, 500, *pack, np.zeros(3))
    assert not b[:, 0, 1, :].any()
    assert 150 < (b[:, 0, 2, 0] > 0).sum() < 350
    assert np.allclose(b[:, :, :, 15].sum(axis=2), 240.0)
    assert np.allclose(b[:, :, :, 0].sum(axis=2), 240 + 25 * (x[:, 2:3] - 4))
    assert np.allclose(b[:, :, :, 1].sum(axis=2), x[:, :2])
    assert np.allclose(q.sum(1), x[:, :2])
    for j in range(48):
        active = np.arange(10) != 1
        five = lineup(pack[0][0], b[j, 0], np.full(10, 24.0), active, np.arange(5), float(j), 0, 12.0)
        assert len(set(five)) == 5 and 1 not in five


def test_distribution_and_mc(average):
    pack = prepare(average, {})
    x = batch(12345, 20000, *pack, np.zeros(3))[0]
    d = x[:, 0] - x[:, 1]
    print(
        "spread sd, home edge, mc gap, correlation",
        d.std(),
        d.mean(),
        abs(d[:4000].mean() - d.mean()),
        np.corrcoef(x[:, :2].T)[0, 1],
    )
    assert 11 < d.std() < 15 and d.mean() > 0
    assert abs(d[:4000].mean() - d.mean()) < 0.3
    assert 0 < average["league"]["pair"] <= 1
    assert abs(d.std() - average["league"]["margin_sd"]) < 1.0


def test_crew_and_replay(average):
    m = deepcopy(average)
    base, _ = simulate(m, "v1", "main", {}, 1000)
    m["crew"].update(fta=1.2, pf=1.1)
    high, _ = simulate(m, "v1", "main", {}, 1000)
    assert high["stats"]["fta"] > base["stats"]["fta"]
    assert len(base["replay"]["plays"]) > 150
    assert sum(q[0] for q in base["replay"]["quarters"]) == base["replay"]["score"][0]
    assert seed_for("g", "1", "main") != seed_for("g", "1", "refresh")
