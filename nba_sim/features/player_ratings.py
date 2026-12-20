from collections import defaultdict

import numpy as np
from scipy.optimize import minimize_scalar
from scipy.special import betaln

from ..config import norm
from .rotation import probability


def shrinkage(counts, means, as_of):
    # Marginal beta-binomial likelihood with fractional, recency-weighted counts.
    a = np.array(counts)
    if len(a) < 10:
        return 1.0
    n, m = a.T
    p = np.clip(means, 1e-4, 1 - 1e-4)

    def loss(k):
        return -np.sum(betaln(m + k * p, n - m + k * (1 - p)) - betaln(k * p, k * (1 - p)))

    return float(minimize_scalar(loss, bounds=(1, 1000), method="bounded").x)


def ratings(h, as_of, half_life=10):
    by = defaultdict(list)
    for r in h.players:
        by[r["pid"]].append(r)
    current = {p["pid"]: p for ps in h.rosters.values() for p in ps}
    for pid in current:
        by[pid]
    buckets = defaultdict(list)
    for gid, g in h.games.items():
        for tm in (g["home"], g["away"]):
            buckets[tm].append(gid)
    recency = {}
    lines = {}
    positions = {}
    for pid, ps in by.items():
        a = current.get(pid) or ps[-1]
        tm = a["team"]
        if tm in h.rosters and pid not in current:
            continue
        if pid not in current and ps[-1]["game_id"] not in buckets[tm][-10:]:
            continue
        pos = (a.get("pos") or next((r["pos"] for r in reversed(ps) if r["pos"]), "F"))[0]
        positions[pid] = pos
        for i, p in enumerate(reversed(ps)):
            recency[pid, p["game_id"]] = 0.5 * (1 + 2 ** (-i / half_life))
        lines[pid] = (ps, a, tm)
    zone = defaultdict(lambda: np.zeros((5, 2)))
    pos_zone = defaultdict(lambda: np.zeros((5, 2)))
    league = np.zeros((5, 2))
    for s in h.shots:
        pid = s["pid"]
        w = recency.get((pid, s["game_id"]), 1.0)
        v = np.array([w, w * s["made"]])
        z = s["zone"]
        zone[pid][z] += v
        league[z] += v
        pos_zone[positions.get(pid, "")][z] += v
    # Jeffreys smoothing also covers unseen zones.
    lp = (league[:, 1] + 0.5) / (league[:, 0] + 1)
    mix = (league[:, 0] + 0.5) / (league[:, 0].sum() + 2.5)
    priors = {
        pos: (z[:, 1] + np.sqrt(z[:, 0] + 1) * lp) / (z[:, 0] + np.sqrt(z[:, 0] + 1))
        for pos, z in pos_zone.items()
    }
    counts, means = [], []
    for pid, z in zone.items():
        mask = z[:, 0] > 0
        counts.extend(z[mask])
        means.extend(priors.get(positions.get(pid), lp)[mask])
    k = shrinkage(counts, means, as_of)
    fields = "pts fga fta ft ast tov orb drb stl blk pf".split()

    def vector(p):
        stats = h.games[p["game_id"]]["stats"][p["team"]]
        poss = stats["poss"] * p["minutes"] * 5 / max(1, stats["minutes"])
        return np.array([poss] + [p[f] for f in fields])

    summed = np.zeros(1 + len(fields))
    position = defaultdict(lambda: np.zeros_like(summed))
    totals = {}
    for pid, (ps, a, tm) in lines.items():
        v = sum((recency[pid, r["game_id"]] * vector(r) for r in ps), start=np.zeros_like(summed))
        position[positions[pid]] += v
        totals[pid] = v
        summed += v
    base = summed[1:] / max(1, summed[0])
    strength = np.median([v[0] for v in totals.values() if v[0] > 0] or [1])
    out = defaultdict(list)
    for pid, (ps, a, tm) in lines.items():
        pos = positions[pid]
        v = totals[pid]
        prior = position[pos]
        mu = (prior[1:] + strength * base) / (prior[0] + strength)
        r = dict(zip(fields, (v[1:] + strength * mu) / (v[0] + strength)))
        shots = zone[pid]
        z = pos_zone[pos]
        freq = (z[:, 0] + k * mix) / (z[:, 0].sum() + k)
        prob = (shots[:, 1] + k * priors.get(pos, lp)) / (shots[:, 0] + k)
        usage = r["fga"] + 0.44 * r["fta"] + r["tov"]
        ft_prior = (prior[4] + k * (summed[4] + 0.5) / (summed[3] + 1)) / (prior[3] + k)
        minutes = [p["minutes"] for p in ps if p["minutes"] > 0]
        m = float((np.mean(minutes[-10:]) + np.mean(minutes)) / 2) if minutes else 0.0
        start = sum(r["starter"] for r in ps[-5:]) / max(len(ps[-5:]), 1)
        age = a.get("age")
        injury = next(
            (
                x["status"]
                for x in h.injuries.get(tm, [])
                if x["pid"] == pid or (not x["pid"] and norm(x["name"]) == norm(a["name"]))
            ),
            "Available",
        )
        activity = sum(x["minutes"] > 0 for x in ps[-10:]) / max(1, len(ps[-10:]))
        if not ps or not minutes:
            m = 0.0 if a.get("depth", 99) != 1 else 24.0
        recent = float(np.mean(minutes[-5:])) if minutes else 0.0
        stamina = (recent + 1) / (m + 1) if m else 1.0
        if age:
            stamina *= np.sqrt(27 / age)
        out[tm].append(
            dict(
                pid=pid,
                name=a["name"],
                team=tm,
                pos=pos,
                age=age,
                mins=m,
                activity=activity,
                starter=start,
                depth=a.get("depth"),
                zone=prob.tolist(),
                freq=((shots[:, 0] + k * freq) / (shots[:, 0].sum() + k)).tolist(),
                usage=usage,
                turnover=r["tov"] / max(usage, 0.001),
                ftr=r["fta"] / max(r["fga"], 0.001),
                ft_pct=(v[4] + k * ft_prior) / (v[3] + k),
                rates={f: float(100 * x) for f, x in r.items()},
                stamina=float(stamina),
                status=injury,
                available=probability(injury, as_of),
                games=len(ps),
                off=0.0,
                defense=0.0,
            )
        )
    population = [p for ps in out.values() for p in ps]
    for p in population:
        r = p["rates"]
        p["impact"] = (
            r["pts"]
            + r["ast"]
            + r["orb"]
            + r["drb"]
            + r["stl"]
            + r["blk"]
            - r["tov"]
            - r["pf"]
            - r["fga"]
            - 0.44 * r["fta"]
        )
    for i, p in enumerate(sorted(population, key=lambda p: p["impact"])):
        p["rating"] = round(40 + 59 * i / max(1, len(population) - 1))
    return dict(out), dict(k=k, zone=lp.tolist(), freq=mix.tolist())
