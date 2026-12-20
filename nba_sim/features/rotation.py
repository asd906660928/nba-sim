import numpy as np


def probability(status, as_of):
    return {
        "out": 0.0,
        "doubtful": 0.15,
        "questionable": 0.5,
        "day-to-day": 0.5,
        "probable": 0.9,
        "suspended": 0.0,
        "out for season": 0.0,
    }.get(status.lower(), 1.0)


def rotation(players, coach, as_of):
    rated = []
    for p in players:
        prior = p["mins"]
        if p["depth"] == 1:
            prior = max(prior, coach["starter_minutes"])
        start = p["starter"] + int(p["depth"] == 1)
        weight = prior * (p["activity"] if p["depth"] is None and p["games"] else 1)
        if "forecast" in p:
            weight = p["forecast"]
            if p["depth"] == 1:
                weight = max(weight, prior)
        rated.append(dict(p, start=start, weight=weight, clutch=coach["clutch"].get(p["pid"], 0)))
    rated.sort(key=lambda p: (-p["weight"], -p["start"], p["pid"]))
    if sum(p["available"] > 0 for p in rated) < 5:
        raise ValueError("少于五位可出场球员")
    return rated


def minutes(players, as_of, seed):
    rng = np.random.default_rng(seed)
    for _ in range(1000):
        available = np.array([rng.random() < p["available"] for p in players])
        if available.sum() >= 5:
            break
    else:
        raise ValueError("insufficient active players")
    w = np.array([max(1.0, p["weight"]) for p in players]) * available
    x = np.zeros(len(w))
    for _ in range(len(w)):
        x += w * (240 - x.sum()) / w.sum()
        if x.max() <= 48.00001:
            break
        w[x >= 48] = 0
        x = np.minimum(x, 48.0)
    return x
