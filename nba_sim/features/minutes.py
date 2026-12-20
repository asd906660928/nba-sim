from collections import defaultdict

import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor
from threadpoolctl import threadpool_limits

from ..config import et_day, shift


def vector(past, pid, today):
    """All inputs are team games strictly before the prediction date."""
    ps = [v.get(pid) for day, v in past]
    minutes = np.array([p["minutes"] if p else 0.0 for p in ps])
    starts = np.array([int(p["starter"]) if p else 0 for p in ps])
    listed = np.array([p is not None for p in ps])
    played = minutes[minutes > 0]
    out = []
    for w in (1, 2, 3, 5, 10):
        out.extend(
            [
                minutes[-w:].mean(),
                starts[-w:].mean(),
                listed[-w:].mean(),
                played[-w:].mean() if len(played) else 0.0,
                (minutes[-w:] > 0).mean(),
            ]
        )
    # Distinguish an absence from a short stint, a long layoff, or a bench DNP.
    appearances = np.flatnonzero(minutes > 0)
    days_since = len(past) - 1 - appearances[-1] if len(appearances) else len(past)
    out.extend(
        [
            days_since,
            (minutes[-5:] == 0).sum(),
            minutes[-3:].max(),
            minutes[-10:].max(),
            played[-1] - played[-2] if len(played) >= 2 else 0.0,
            played[-1] - played[-5:].mean() if len(played) else 0.0,
            sum(p.get("pf", 0) for p in ps[-2:] if p),
            sum(p.get("pts", 0) for p in ps[-3:] if p),
            int(bool(len(starts) > 1 and starts[-1] != starts[-2])),
            int(shift(today, -2) == past[-1][0]),
            np.mean([len(team) for _, team in past[-3:]]),
        ]
    )
    out.extend(
        [
            minutes.mean(),
            starts.mean(),
            np.std(played[-10:]) if len(played) else 0.0,
            np.median(played[-10:]) if len(played) else 0.0,
            len(played),
            int(today == shift(past[-1][0], 1)),
            sum(
                1
                for day, r in past[-3:]
                if day >= shift(today, -4) and r.get(pid, {}).get("minutes", 0) > 0
            ),
        ]
    )
    return out


def estimate(h, players, as_of):
    history = defaultdict(list)
    box = defaultdict(dict)
    for p in h.players:
        box[p["game_id"], p["team"]][p["pid"]] = p
    X, Y = [], []
    for gid, g in h.games.items():
        for tm in (g["home"], g["away"]):
            past = history[tm]
            current = box[gid, tm]
            if len(past) >= 3:
                for pid in sorted({pid for _, r in past[-10:] for pid in r}):
                    X.append(vector(past, pid, g["day"]))
                    Y.append(current.get(pid, {}).get("minutes", 0.0))
            past.append((g["day"], current))
    if len(Y) < 100:
        return
    target = [p for tm, ps in players.items() if history[tm] for p in ps if p["games"]]
    if not target:
        return
    with threadpool_limits(limits=1):
        model = HistGradientBoostingRegressor(
            loss="absolute_error", max_iter=55, max_depth=4, random_state=0, early_stopping=False
        ).fit(X, Y)
        values = model.predict([vector(history[p["team"]], p["pid"], et_day(as_of)) for p in target])
    for p, y in zip(target, values):
        p["forecast"] = float(np.clip(y, 0.0, 48.0))
