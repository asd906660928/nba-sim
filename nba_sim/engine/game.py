import hashlib

import numpy as np
from scipy.special import logit

from . import possession as kernel

STAT_KEYS = "minutes pts fg fga three tpa ft fta orb drb ast tov stl blk pf regulation".split()
ZONES = "篮下 禁区 中距离 底角三分 弧顶三分".split()


def seed_for(game_id, version, run_type):
    return int.from_bytes(hashlib.sha256(f"{game_id}|{version}|{run_type}".encode()).digest()[:4], "big")


def prepare(match, params):
    sides = match["sides"]
    league = match["league"]
    crew = match["crew"]
    size = max(len(s["players"]) for s in sides)
    players = np.zeros((2, size, 27))
    teams = np.zeros((2, 18))
    offsets = params.get("offsets", {})
    pace = np.mean([s["style"]["pace"] for s in sides]) * crew["pace"] * np.exp(offsets.get("pace", 0))
    for i, side in enumerate(sides):
        opp = sides[1 - i]
        style = side["style"]
        defense = opp["style"]
        coach = side["coach"]
        sign = 1 - 2 * i
        prior = params.get("residuals", {})
        adj = prior.get(side["team"], [0, 0])[0] + prior.get(opp["team"], [0, 0])[1]
        mu = league["home"] * sign / 2 + side["effect"] + offsets.get("ppp", 0) + adj
        force = defense["forced"] / league["turnover"] * np.exp(offsets.get("tov", 0))
        foul = defense["pf"] / league["pf"] * crew["pf"]
        ft_scale = crew["fta"] * crew["bias"] ** sign * np.exp(offsets.get("fta", 0))
        extra = league.get("event", {})
        force *= extra.get("exposure", 1.0)
        mu -= extra.get("center", 0)
        teams[i] = [
            pace,
            mu,
            force,
            foul * extra.get("nonshoot", 0.10),
            ft_scale * extra.get("shoot", 0.8),
            style["transition"],
            style["orb"] * np.exp(offsets.get("orb", 0)),
            coach["garbage"],
            coach["foul"],
            coach["depth"],
            offsets.get("two", 0),
            offsets.get("three", 0),
            extra.get("fatigue", 0.0),
            extra.get("fast", 0.0),
            extra.get("heave", 0.0),
            extra.get("steal", 0.57),
            extra.get("block", 0.1),
            extra.get("assist", 0.62),
        ]
        for j, p in enumerate(side["players"]):
            x = players[i, j]
            rates = p["rates"]
            x[:15] = [
                p["available"],
                p["weight"],
                p["start"],
                p["stamina"],
                p["clutch"],
                p["usage"],
                p["turnover"],
                p["ft_pct"],
                p["ftr"],
                rates["orb"],
                rates["drb"],
                rates["ast"],
                rates["stl"],
                rates["blk"],
                rates["pf"],
            ]
            freq = (
                np.array(p["freq"])
                * np.sqrt(np.array(style["freq"]) * defense["allowed_freq"])
                / league["freq"]
            )
            x[15:20] = np.cumsum(freq / freq.sum())
            x[20:25] = logit(p["zone"]) + logit(defense["allowed"]) - logit(league["zone"])
            x[25] = p["off"]
            x[26] = p["defense"]
    noise = np.array(
        [league["pace_sd"], league["shared"] * 2.0, league["independent"] * 2.0, league.get("pair", 0.0)]
    )
    return players, teams, noise


def replay(match, pack, seed, adjust):
    stats = np.zeros((2, pack[0].shape[1], 16))
    periods = np.zeros((8, 2))
    log = np.zeros((4096, 17), np.int64)
    a, b, q, _, _, n = kernel.game(seed, *pack, adjust, stats, periods, log)
    text = []

    def name(i, j):
        return match["sides"][i]["players"][j]["name"]

    for (
        period,
        sec,
        s,
        j,
        event,
        z,
        ft,
        made,
        ast,
        reb,
        again,
        action,
        h,
        v,
        defender,
        fast,
        tactic,
    ) in log[:n]:
        quarter = f"第{period}节" if period <= 4 else f"加时{period - 4}"
        desc = [
            "",
            "失误",
            "失误，" + (name(1 - s, action) if action >= 0 else "") + " 抢断",
            "造成 " + name(1 - s, defender) + (" 战术犯规" if tactic else " 防守犯规"),
            "命中",
            "投篮被犯规",
            "被封盖",
            "未中",
        ][event]
        if event == 6:
            desc += "（" + name(1 - s, action) + "）"
        if z >= 0:
            desc = ZONES[z] + desc
        if ast >= 0:
            desc += "，" + name(s, ast) + " 助攻"
        if ft:
            desc += f"，罚球 {made}/{ft}"
        if reb >= 0:
            desc += "，" + name(s if again else 1 - s, reb) + (" 前场篮板" if again else " 后场篮板")
        tm = match["sides"][s]["team"]
        text.append(
            f"{quarter} {sec // 60:02}:{sec % 60:02}　{tm} {'快攻 ' if fast else ''}{name(s, j)} {desc}　{h}–{v}"
        )
    return dict(score=[int(a), int(b)], quarters=periods[:q].astype(int).tolist(), plays=text, seed=seed)
