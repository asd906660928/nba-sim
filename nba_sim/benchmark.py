"""Run the convergence check with an actual fixture and pre-game features."""

import argparse
from time import perf_counter

import numpy as np

from .config import dump, et_day, stamp
from .db import connect, games
from .engine.game import prepare, seed_for
from .engine.possession import batch
from .features import build, matchup
from .parameters import current, revision


def benchmark(db, game_id=None):
    at = stamp()
    event = next(
        (
            g
            for g in games(db, et_day(at))
            if g["tip_utc"] > at and (not game_id or g["game_id"] == game_id)
        ),
        None,
    )
    if not event:
        raise ValueError("美东当日无符合要求的待赛场次")
    params = current(db, at)
    f = build(db, at, half_life=params["half_life"])
    m = matchup(f, event, at)
    pack = prepare(m, params)
    seed = seed_for(event["game_id"], revision(), "benchmark")
    adj = np.zeros(3)
    batch(seed, 10, *pack, adj)
    output = {"game_id": event["game_id"], "seed": seed, "revision": revision()}
    for n in (4000, 5000, 20000):
        start = perf_counter()
        r = batch(seed, n, *pack, adj)[0]
        duration = perf_counter() - start
        d = r[:, 0] - r[:, 1]
        output[str(n)] = dict(seconds=duration, mean=float(d.mean()), sd=float(d.std()))
    output["difference"] = abs(output["4000"]["mean"] - output["20000"]["mean"])
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--game")
    args = parser.parse_args()
    print(dump(benchmark(connect(), args.game)))
