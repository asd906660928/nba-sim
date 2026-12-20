import re

from ..config import et_day, norm, stamp, team
from ..db import one, put
from .odds import number

BASE = "https://cdn.nba.com/static/json/"


def schedule(feed):
    doc, _ = feed.get(BASE + "staticData/scheduleLeagueV2.json")
    games = {}
    for day in (doc or {}).get("leagueSchedule", {}).get("gameDates", []):
        for g in day["games"]:
            if not g.get("gameDateTimeUTC"):
                continue
            tip = stamp(g["gameDateTimeUTC"])
            games[
                et_day(tip), team(g["homeTeam"]["teamTricode"]), team(g["awayTeam"]["teamTricode"])
            ] = (str(g["gameId"]), tip)
    return games


def details(feed, nba_id):
    if not nba_id:
        return None
    box, _ = feed.get(BASE + f"liveData/boxscore/boxscore_{nba_id}.json")
    if (box or {}).get("game", {}).get("gameStatus") != 3:
        return None
    events, _ = feed.get(BASE + f"liveData/playbyplay/playbyplay_{nba_id}.json")
    return box["game"], (events or {}).get("game", {}).get("actions", [])


def enrich(cdn, players, plays):
    box, actions = cdn
    roster = {(p["team"], norm(p["name"])): p for p in players}
    by_id = {}
    for side in ("homeTeam", "awayTeam"):
        tm = team(box[side]["teamTricode"])
        for a in box[side]["players"]:
            p = roster.get((tm, norm(a.get("name", ""))))
            if not p:
                continue
            by_id[str(a["personId"])] = p["pid"]
            m = re.match(r"PT(\d+)M([\d.]+)S", a.get("statistics", {}).get("minutes", ""))
            if m:
                p["minutes"] = int(m[1]) + float(m[2]) / 60
    shots = {}
    for a in actions:
        if not a.get("isFieldGoal") or str(a["personId"]) not in by_id:
            continue
        xy = [number(a.get(k)) for k in ("xLegacy", "yLegacy")]
        if None in xy or abs(xy[0]) > 250 or not -60 <= xy[1] <= 940:
            continue
        m = re.match(r"PT(\d+)M([\d.]+)S", a.get("clock", ""))
        if m:
            shots[by_id[str(a["personId"])], a["period"], round(60 * int(m[1]) + float(m[2]))] = xy
    for p in plays:
        if p["shot"] in (2, 3) and p["ids"]:
            xy = shots.get((p["ids"][0], p["period"], round(p["remain"])))
            if xy:
                p["x"], p["y"] = 25 + xy[0] / 10, xy[1] / 10
    return plays


def lines(db, doc, at):
    for g in (doc or {}).get("games", []):
        rec = one(
            db,
            "select * from games where nba_id=? and tip_utc>? and status='scheduled'",
            str(g["gameId"]),
            at,
        )
        if not rec:
            continue
        buckets = {}
        for market in g.get("markets", []):
            name = str(market.get("name", "")).lower()
            if not any(k in name for k in ("spread", "moneyline", "money line")):
                continue
            for book in market.get("books", []):
                for o in book.get("outcomes", []):
                    side = str(o.get("type", o.get("outcomeType", ""))).lower()
                    if side not in ("home", "away"):
                        continue
                    for stage, prefix in [("open", "opening"), ("current", "")]:

                        def get(k):
                            return number(o.get(prefix + k.title() if prefix else k))

                        price = get("odds") or get("price")
                        v = buckets.setdefault((str(book.get("name", "NBA")), stage), {})
                        if "spread" in name:
                            if side == "home":
                                v["spread"] = get("spread") if get("spread") is not None else get("line")
                            v[side + "_odds"] = price
                        else:
                            v[side + "_ml"] = price
        for (book, kind), data in buckets.items():
            if any(z is not None for z in data.values()):
                put(
                    db,
                    "line_snapshots",
                    at,
                    game_id=rec["game_id"],
                    source="NBA/" + book,
                    kind=kind,
                    **data,
                )
