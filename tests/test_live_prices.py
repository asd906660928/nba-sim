import json

import numpy as np

from nba_sim.dispatch import archive_grid
from nba_sim.market import line_grid, probabilities


def test_line_prices_and_pushes(tmp_path):
    draws = np.array([[99, 101], [106, 102], [105, 100], [100, 104]])
    op = {"spread": 2.5, "total": 204.5}
    q = {"spread": -4.0, "total": 204.0, "source": "DraftKings"}
    grid = line_grid(draws, op, q)
    assert grid["spread"]["-4.0"] == 37.5
    assert grid["total"]["204.0"] == 62.5
    for k, stat in [("spread", "cover"), ("total", "over")]:
        for line, p in grid[k].items():
            assert p == 100 * probabilities(draws, {k: float(line)})[stat]
    assert line_grid(draws, {}, {}) == {}
    g = {
        "game_id": "100",
        "home": "CHA",
        "away": "BOS",
        "created_at": "2026-01-01T10:00:00+00:00",
        "tip_utc": "2026-01-01T11:00:00+00:00",
        "context": {"opening": op, "current": q},
        "blend": {"converged": True, "line_grid": grid, "n": 4},
    }
    archive_grid(tmp_path, "2026-01-01", [g, {**g, "game_id": "skip", "created_at": g["tip_utc"]}])
    data = json.loads((tmp_path / "2026-01-01-lines.json").read_text("utf8"))
    assert list(data["games"]) == ["100"]
    assert data["games"]["100"]["total"] == grid["total"]
