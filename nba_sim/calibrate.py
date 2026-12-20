import json

import numpy as np
from scipy.optimize import minimize_scalar
from scipy.special import logit

from .config import dump
from .parameters import REGISTRY


def metrics(s):
    div = lambda x, y: x / max(1.0, y)
    return dict(
        pace=div(s["poss"] * 240, s["minutes"]),
        ppp=div(s["pts"], s["poss"]),
        two=div(s["fg"] - s["three"], s["fga"] - s["tpa"]),
        three=div(s["three"], s["tpa"]),
        fta=div(s["fta"] * 240, s["minutes"]),
        tov=div(s["tov"], s["poss"]),
        orb=div(s["orb"], s["orb"] + s["drb"]),
    )


def temperature(samples):
    x = logit(np.clip([s["model"]["raw_win"] for s in samples], 0.0001, 0.9999))
    y = np.array([s["hp"] > s["ap"] for s in samples], float)

    def loss(t):
        return np.logaddexp(0, x / t).sum() - np.dot(y, x / t) + 0.5 * np.log(t) ** 2

    return float(minimize_scalar(loss, bounds=REGISTRY["temperature"][1:], method="bounded").x)


def update(params, samples, day):
    if not samples or not all(
        s["locked"] and s["created_at"] < s["tip_utc"] and s["day"] <= day for s in samples
    ):
        raise ValueError("Only frozen out-of-sample rows are eligible")
    p = json.loads(dump(params))
    window = samples[-p["window"] :]
    predicted = [metrics(s["model"]["stats"]) for s in window]
    observed = [metrics(t) for s in window for t in s["actual"].values()]
    changes = {}
    for k in observed[0]:
        obs = float(np.mean([r[k] for r in observed]))
        pred = float(np.mean([r[k] for r in predicted]))
        # Reconcile a rolling window of forecasts made under different revisions.
        slope = 2 if k == "ppp" else 1
        if k in ("two", "three"):
            diff = logit(np.clip(obs, 0.01, 0.99)) - logit(np.clip(pred, 0.01, 0.99))
        else:
            diff = np.log(max(0.001, obs) / max(0.001, pred)) * slope
        old = p["offsets"].get(k, 0.0)
        center = np.mean([s.get("offsets", {}).get(k, 0.0) for s in window])
        move = p["damping"] * diff
        if (center + diff - old) * diff <= 0:
            move = 0.0
        else:
            move = np.sign(move) * min(abs(move), abs(center + diff - old))
        new = float(np.clip(old + move, -0.35, 0.35))
        p["offsets"][k] = new
        changes[k] = dict(before=old, after=new, actual=obs, sim=pred)
    alpha = p["residual_decay"]
    for s in samples:
        if s["day"] != day:
            continue
        for team, own, other in ((s["home"], "home", "away"), (s["away"], "away", "home")):
            old = p["residuals"].get(team, [0.0, 0.0])

            def err(side):
                return (s["hp" if side == "home" else "ap"] - s["model"][side]) / max(
                    1, s["model"]["stats"]["poss"]
                )

            p["residuals"][team] = [
                float(np.clip((1 - alpha) * value + alpha * err(side), -0.25, 0.25))
                for value, side in zip(old, [own, other])
            ]
    p["temperature"] = temperature(samples[-p["temperature_window"] :])
    from .market import learn

    learn(samples, p)
    p["alerts"] = []
    for k in ("temperature", "w_margin", "w_total", *p["offsets"]):
        lo, hi = REGISTRY[k][1:] if k in REGISTRY else (-0.35, 0.35)
        v = p[k] if k in REGISTRY else p["offsets"][k]
        p["bounds"][k] = p["bounds"].get(k, 0) + 1 if min(abs(v - lo), abs(v - hi)) < 1e-4 else 0
        if p["bounds"][k] >= 2:
            p["alerts"].append(f"{k} 连续触及边界，存在结构性偏差")
        if k in REGISTRY:
            changes[k] = dict(before=params[k], after=v)
    return p, changes
