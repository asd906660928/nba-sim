import numpy as np

from .db import one, rows
from .engine.game import prepare, seed_for
from .engine.montecarlo import rate, summary
from .engine.possession import batch


def decimal(odds):
    value = float(odds)
    if not np.isfinite(value):
        raise ValueError("赔率无效")
    if value <= -100:
        return 1 - 100 / value
    if value >= 100:
        return 1 + value / 100
    if value > 1:
        return value
    raise ValueError("赔率无效")


def implied(line):
    if not line or not line.get("home_ml") or not line.get("away_ml"):
        return None
    try:
        h, a = (1 / decimal(line[k]) for k in ("home_ml", "away_ml"))
        return h / (h + a)
    except ValueError:
        return None


def snapshots(db, g, as_of, source="DraftKings"):
    quotes = rows(
        db,
        """SELECT * FROM line_snapshots WHERE game_id=? AND fetched_at<=? AND fetched_at<?
        AND kind!='close' AND source LIKE ? ORDER BY fetched_at,id""",
        g["game_id"],
        as_of,
        g["tip_utc"],
        source,
    )
    if not quotes:
        return {}, {}
    src = quotes[0]["source"]
    quotes = [q for q in quotes if q["source"] == src]
    start = next((q for q in quotes if q["kind"] == "open"), quotes[0])
    latest = next((q for q in reversed(quotes) if q["kind"] == "current"), quotes[-1])
    return start, latest


def comparison(db, gid):
    def get(kind):
        return one(
            db,
            "SELECT * FROM line_snapshots WHERE game_id=? AND kind=? AND source='DraftKings' ORDER BY fetched_at LIMIT 1",
            gid,
            kind,
        )

    return get("open"), get("close")


def weight(x, y, prior_n=60):
    if not len(x):
        return 0.35
    slope = np.dot(x, y) / np.dot(x, x) if np.dot(x, x) > 1e-12 else 0.35
    return float(
        np.clip((len(x) * np.clip(slope, 0.0, 1.0) + 0.35 * prior_n) / (len(x) + prior_n), 0.05, 0.8)
    )


def learn(samples, params):
    for key, k, sign in [("margin", "spread", -1), ("total", "total", 1)]:
        x, y = [], []
        for r in samples:
            base = (r.get("available_open", r.get("opening")) or {}).get(k)
            if base is None:
                continue
            x.append(r["model"][key] - sign * base)
            y.append(r["hp"] + sign * r["ap"] - sign * base)
        params["w_" + key] = weight(x, y, params["prior_n"])


def probabilities(draws, line):
    p = {}
    if line.get("spread") is not None:
        p["cover"] = rate(draws[:, 0] - draws[:, 1] + line["spread"])
    if line.get("total") is not None:
        p["over"] = rate(draws[:, 0] + draws[:, 1] - line["total"])
    return p


def line_grid(draws, opening, current, radius=15):
    """Price half-point and integer lines on the exact same simulated scores."""
    result = {}
    for key, stat in (("spread", "cover"), ("total", "over")):
        prices = [q[key] for q in (opening, current) if q.get(key) is not None]
        if not prices or not all(np.isfinite(x) for x in prices):
            continue
        center = prices[-1]
        levels = {round(center * 2) + i for i in range(-2 * radius, 2 * radius + 1)}
        levels.update(round(x * 2) for x in prices)
        result[key] = {
            f"{i / 2:.1f}": round(100 * probabilities(draws, {key: i / 2})[stat], 4)
            for i in sorted(levels)
        }
    return result


def movement(opening, current, model, other, previous):
    def diff(x, y):
        return None if x is None or y is None else y - x

    def direction(a, b):
        if a is None or b is None:
            return "缺数据"
        if a * b == 0:
            return "持平"
        return "同向" if a * b > 0 else "反向"

    def transform(l):
        return [l.get("spread"), l.get("total"), implied(l)]

    result = {}
    a, b = transform(opening), transform(current)
    oa, ob = map(transform, other)
    predicted = [-model["margin"], model["total"], model["win"]]
    for i, k in enumerate(("spread", "total", "win")):
        change = diff(a[i], b[i])
        result[k] = dict(
            open=a[i],
            current=b[i],
            change=change,
            source=direction(change, diff(oa[i], ob[i])),
            model=direction(change, diff(a[i], predicted[i])),
            revision=diff(previous.get("margin" if not i else k), model["margin" if not i else k]),
        )
    return result


def anchor(match, version, params, pure, opening, current, run_type, n=5000, details=True):
    if not any(opening.get(k) is not None for k in ("spread", "total")):
        return None
    target = np.array([pure["margin"], pure["total"]], dtype=float)
    for j, (key, k, sign) in enumerate([("margin", "spread", -1), ("total", "total", 1)]):
        if opening.get(k) is not None:
            w = params["w_" + key]
            target[j] = w * target[j] + (1 - w) * sign * opening[k]
    pack = prepare(match, params)
    seed = seed_for(match["game_id"], version, run_type + "-blend")
    delta = np.zeros(3)
    history = []
    # The initial pace adjustment is held fixed during the two efficiency solves.
    delta[2] = np.log(target[1] / pure["total"]) * params["pace_share"]
    for size in (1000, n):
        for iteration in range(18):
            raw = batch(seed, size, *pack, delta)
            scores = raw[0][:, :2].mean(0)
            obs = np.array([scores[0] - scores[1], scores.sum()])
            residual = target - obs
            history.append(
                dict(n=size, margin=float(obs[0]), total=float(obs[1]), offset=delta.tolist())
            )
            if np.max(np.abs(residual)) <= 0.2:
                break
            if iteration == 17:
                return dict(converged=False, target=target.tolist(), trace=history)
            error = np.array([residual[1] + residual[0], residual[1] - residual[0]]) / 2
            # d(E points)/d(logit) uses the empirical two/three attempt mix.
            mean = raw[1].sum(axis=2).mean(axis=0)
            for i, s in enumerate(mean):
                a2 = s[3] - s[5]
                p2 = (s[2] - s[4]) / max(1, a2)
                p3 = s[4] / max(1, s[5])
                jac = 2 * a2 * p2 * (1 - p2) + 3 * s[5] * p3 * (1 - p3)
                delta[i] += error[i] / max(1, jac)
    out = summary(match, pack, raw, seed, delta, params["temperature"], details)
    if details:
        out["line_grid"] = line_grid(raw[0], opening, current)
    out.update(
        converged=True,
        target=target.tolist(),
        trace=history,
        opening=probabilities(raw[0], opening),
        current=probabilities(raw[0], current),
    )
    return out
