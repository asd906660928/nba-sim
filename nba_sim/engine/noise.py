"""Estimate variance components with a pooled, neutral pilot simulation."""

import numpy as np

from .game import prepare
from .possession import batch


def neutral(league, as_of):
    style = dict(
        pace=league["pace"],
        forced=league["turnover"],
        pf=league["pf"],
        transition=0.25,
        orb=league["orb"],
        freq=league["freq"],
        allowed_freq=league["freq"],
        allowed=league["zone"],
    )
    league_event = league.get("event", {})
    r = league_event.get("base", {})
    coach = dict(clutch={}, depth=10, garbage=20, foul=45)

    def side(i):
        ps = [
            dict(
                pid=str(i * 10 + j),
                name=f"P{i}-{j}",
                team=str(i),
                weight=24.0,
                available=1.0,
                start=float(j < 5),
                stamina=1.0,
                clutch=0.0,
                usage=0.2,
                turnover=league["turnover"],
                ft_pct=r.get("ft", 0.78),
                ftr=r.get("ftr", 0.27),
                rates={k: 1.0 for k in ("orb", "drb", "ast", "stl", "blk", "pf")},
                freq=league["freq"],
                zone=league["zone"],
                off=0.0,
                defense=0.0,
                status="Available",
            )
            for j in range(10)
        ]
        return dict(team=str(i), players=ps, effect=0.0, style=style, coach=coach)

    return dict(
        game_id="neutral",
        sides=[side(0), side(1)],
        league=league,
        crew=dict(pf=1.0, fta=1.0, pace=1.0, bias=1.0),
    )


def fit(league, as_of):
    if not league or not league.get("margin_sd"):
        return
    match = neutral(league, as_of)
    p, t, noise = prepare(match, {})

    # Variance bounds are estimated from the same neutral matchup and seeds.
    def pilot(pair):
        noise[3] = pair
        x = batch(27639, 1200, p, t, noise, np.zeros(3))[0][:, :2]
        return np.var(x[:, 0] - x[:, 1]), np.cov(x.T)[0, 1]

    high, cov = pilot(0.0)
    low, _ = pilot(1.0)
    target = league["margin_sd"] ** 2
    league["pair"] = float(np.clip((high - target) / max(1.0, high - low), 0, 1))
    league["independent"] = float(
        np.sqrt(league["independent"] ** 2 + max(0, target - high) / (2 * league["pace"] ** 2))
    )
    rho = np.clip(league["corr"], -0.9, 0.9)
    target_cov = rho * target / (2 * (1 - rho))
    league["shared"] = float(
        np.sqrt(max(0.0, league["shared"] ** 2 + (target_cov - cov) / league["pace"] ** 2))
    )
