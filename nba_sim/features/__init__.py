import numpy as np

from ..config import stamp
from .coach import styles
from .history import history
from .player_ratings import ratings
from .referees import crew, officials
from .rotation import rotation
from .team_style import conditions, team_styles


def build(db, as_of, archive=False, half_life=10):
    h = history(db, as_of, archive)
    players, league = ratings(h, as_of, half_life)
    teams, league = team_styles(h, league, as_of)
    refs = officials(h, as_of)
    coaches = styles(h, as_of)
    from ..engine.noise import fit

    fit(league, as_of)
    import json

    from ..db import one
    from .minutes import estimate
    from .rapm import fit_rapm

    impact = fit_rapm(h, as_of)
    estimate(h, players, as_of)
    for tm, roster in players.items():
        for p in roster:
            p.update(impact.get(p["pid"], {}))
        if tm in teams:
            info = one(
                db,
                "select stats from tracking where team=? and fetched_at<=? order by fetched_at desc limit 1",
                tm,
                stamp(as_of),
            )
            teams[tm]["drives"] = json.loads(info["stats"]).get("DRIVES") if info else None
    return dict(
        teams=teams,
        league=league,
        players=players,
        refs=refs,
        coaches=coaches,
        assignments=h.assignments,
        as_of=stamp(as_of),
    )


def matchup(f, g, as_of):
    if f["as_of"] != stamp(as_of) or stamp(as_of) >= g["tip_utc"]:
        raise ValueError("invalid cutoff")
    crew_names = f["assignments"].get(g["game_id"], [])
    league = f["league"]
    sides = []
    for tm in (g["home"], g["away"]):
        if tm not in f["teams"]:
            raise ValueError(f"{tm} 缺少赛季样本")
        coach = f["coaches"][tm]
        style = f["teams"][tm]
        travel = conditions({tm: style["last"]}, g["day"], g["home"], tm, as_of)
        sides.append(
            dict(
                team=tm,
                players=rotation(f["players"][tm], coach, as_of),
                style=style,
                coach=coach,
                travel=travel,
                effect=float(np.dot(travel, league["travel"])),
            )
        )
    return dict(
        sides=sides,
        league=league,
        crew=crew(f["refs"], crew_names, as_of),
        officials=crew_names,
        game_id=g["game_id"],
    )
