from collections import Counter, defaultdict
from statistics import mean, median


def styles(h, as_of):
    counts = defaultdict(Counter)
    starts = defaultdict(list)
    garb = defaultdict(list)
    tactics = defaultdict(list)
    clutch = defaultdict(Counter)

    def key(g, tm):
        coach = g["home_coach" if g["home"] == tm else "away_coach"]
        return coach or "team/" + tm

    for p in h.players:
        if not p["minutes"]:
            continue
        g = h.games[p["game_id"]]
        k = key(g, p["team"])
        counts[k][p["game_id"]] += 1
        if p["starter"]:
            starts[k].append(p["minutes"])
    for s in h.stints:
        if s["stop"] <= 2580:
            continue
        g = h.games[s["game_id"]]
        for side in ("home", "away"):
            k = key(g, g[side])
            if abs(s["margin"]) <= 5:
                clutch[k].update(s[side + "5"].split(","))
            if abs(s["margin"]) >= 10 and s["start"] >= 2580:
                garb[k].append(abs(s["margin"]))
    for f in h.fouls:
        if 1 <= f["deficit"] <= 8 and 0 < f["remaining"] <= 60 and "shooting" not in f["kind"]:
            tactics[key(h.games[f["game_id"]], f["team"])].append(f["remaining"])
    out = {}
    for t in sorted(set(h.rosters) | {p["team"] for p in h.players}):
        name = next((r["coach"] for r in h.rosters.get(t, []) if r["coach"]), None)
        k = name if name and counts.get(name) else "team/" + t
        out[t] = dict(
            name=name,
            source=k,
            n=len(counts[k]),
            depth=mean(counts[k].values()) if counts[k] else 10,
            starter_minutes=mean(starts[k]) if starts[k] else 0.0,
            garbage=median(garb[k]) if garb[k] else 99,
            foul=sorted(tactics[k])[int(0.8 * len(tactics[k]))] if tactics[k] else 45,
            clutch={p: n / max(clutch[k].values()) for p, n in clutch[k].items()},
        )
    return out
