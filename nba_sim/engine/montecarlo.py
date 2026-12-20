import numpy as np
from scipy.special import expit, logit

from .game import STAT_KEYS, prepare, replay, seed_for
from .possession import batch


def rate(x):
    return float(np.mean((x > 0) + 0.5 * (x == 0)))


def summary(match, pack, raw, seed, adjust, temp=1.0, details=True):
    games, box, periods = raw
    scores = games[:, :2]
    margin = scores[:, 0] - scores[:, 1]
    total = scores.sum(axis=1)
    win = rate(margin)
    q = np.arange(5, 100, 5)

    def dist(x):
        return {str(i): float(v) for i, v in zip(q, np.percentile(x, q))}

    stats = dict(zip(STAT_KEYS, box.sum(axis=2).mean(axis=(0, 1)).tolist()))
    stats["poss"] = float(games[:, 3:].mean())
    out = dict(
        n=len(games),
        seed=seed,
        home=float(scores[:, 0].mean()),
        away=float(scores[:, 1].mean()),
        margin=float(margin.mean()),
        total=float(total.mean()),
        margin_sd=float(margin.std()),
        corr=float(np.corrcoef(scores.T)[0, 1]) if np.all(scores.std(0) > 0) else None,
        raw_win=win,
        win=float(expit(logit(np.clip(win, 0.000001, 0.999999)) / temp)),
        ot=float(np.mean(games[:, 2] > 4)),
        quantiles={
            k: dist(x)
            for k, x in zip(
                ("home", "away", "margin", "total"), (scores[:, 0], scores[:, 1], margin, total)
            )
        },
        stats=stats,
        adjust=adjust.tolist(),
        players={},
        periods=periods.mean(axis=0).round(2).tolist(),
    )
    mean = box.mean(0)
    sd = box.std(0)
    for i, side in enumerate(match["sides"]):
        for j, p in enumerate(side["players"]):
            out["players"][p["pid"]] = dict(
                name=p["name"],
                team=side["team"],
                status=p["status"],
                mean=dict(zip(STAT_KEYS, mean[i, j].round(3).tolist())),
                sd=dict(zip(STAT_KEYS, sd[i, j].round(3).tolist())),
            )
    if details:
        distance = ((scores - scores.mean(0)) ** 2).sum(axis=1)
        distance[(margin > 0) != (win >= 0.5)] = np.inf
        distance[margin == 0] = np.inf
        idx = int(distance.argmin())
        out["replay"] = replay(match, pack, (seed + idx) % 4294967295, adjust)
        if out["replay"]["score"] != scores[idx].tolist():
            raise RuntimeError("Replay mismatch")
    return out


def simulate(match, version, run_type, params, n=5000, details=True):
    seed = seed_for(match["game_id"], version, run_type)
    pack = prepare(match, params)
    delta = np.zeros(3)
    raw = batch(seed, n, *pack, delta)
    return summary(match, pack, raw, seed, delta, params.get("temperature", 1.0), details), raw[0]
