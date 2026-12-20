import re

from ..config import TEAMS, dump, et_day, instant, norm, stamp, team
from ..db import one, put, rows
from . import odds

BASE = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/"


def board(db, doc, at, nba_ids):
    schedule = {}
    for event in doc.get("events", []):
        if event["season"]["type"] not in (2, 3, 5):
            continue
        c = event["competitions"][0]
        sides = {x["homeAway"]: x for x in c["competitors"]}
        h, a = [team(sides[s]["team"]["abbreviation"]) for s in ("home", "away")]
        if h not in TEAMS or a not in TEAMS:
            continue
        gid = str(event["id"])
        tip = stamp(c["date"])
        day = et_day(tip)
        typ = c["status"]["type"]
        state = "final" if typ["completed"] else ("scheduled" if typ["state"] == "pre" else "live")
        if any(w in typ["name"] for w in ("POSTPONED", "CANCELED", "SUSPENDED")):
            state = "deferred"
        scores = [
            int(sides[s].get("score") or 0) if state == "final" else None for s in ("home", "away")
        ]
        nba, tip = nba_ids.get((day, h, a), (None, tip))
        db.execute(
            """INSERT INTO games(game_id,nba_id,day,home,away,tip_utc,status,hp,ap,fetched_at)
            VALUES(?,?,?,?,?,?,?,?,?,?) ON CONFLICT(game_id) DO UPDATE SET nba_id=coalesce(excluded.nba_id,games.nba_id),
            day=excluded.day,tip_utc=excluded.tip_utc,status=excluded.status,hp=excluded.hp,ap=excluded.ap,fetched_at=excluded.fetched_at
            WHERE games.status!='final' AND games.fetched_at<=excluded.fetched_at""",
            (gid, nba, day, h, a, tip, state, *scores, stamp(at)),
        )
        if state == "scheduled" and at < tip:
            odds.save(db, gid, c, at)
            for side, code in zip(("home", "away"), (h, a)):
                schedule[code] = sides[side]["id"]
    return schedule


def clock(s):
    parts = s.split(":")
    return sum(float(v) * 60**i for i, v in enumerate(reversed(parts)))


def athletes(doc):
    for group in doc["boxscore"]["players"]:
        code = team(group["team"]["abbreviation"])
        stats = group["statistics"][0]
        for p in stats["athletes"]:
            a = p["athlete"]
            v = dict(zip(stats["names"], p.get("stats", [])))

            def val(k):
                return int(float(v.get(k) or 0)) if v.get(k) not in ("--", "-", "N/A") else 0

            def pair(k):
                s = v.get(k, "")
                return map(int, s.split("-")) if re.fullmatch(r"\d+-\d+", s) else (0, 0)

            fg, fga = pair("FG")
            three, tpa = pair("3PT")
            ft, fta = pair("FT")
            m = str(v.get("MIN", 0))
            yield dict(
                pid=str(a["id"]),
                name=a["displayName"],
                pos=a.get("position", {}).get("abbreviation", ""),
                team=code,
                starter=int(p.get("starter", False)),
                minutes=clock(m) / 60 if ":" in m else val("MIN"),
                fg=fg,
                fga=fga,
                three=three,
                tpa=tpa,
                ft=ft,
                fta=fta,
                pts=val("PTS"),
                orb=val("OREB"),
                drb=val("DREB"),
                ast=val("AST"),
                tov=val("TO"),
                stl=val("STL"),
                blk=val("BLK"),
                pf=val("PF"),
                pm=val("+/-"),
            )


def events(doc):
    teams = {str(t["team"]["id"]): team(t["team"]["abbreviation"]) for t in doc["boxscore"]["teams"]}
    for p in doc.get("plays", []):
        q = p["period"]["number"]
        sec = clock(p["clock"]["displayValue"])
        ids = [
            str(a["athlete"]["id"]) for a in p.get("participants", []) if a.get("athlete", {}).get("id")
        ]
        desc = p.get("text", "").lower()
        kind = p["type"]["text"].lower()
        coord = p.get("coordinate", {})
        yield dict(
            team=teams.get(str(p.get("team", {}).get("id"))),
            ids=ids,
            period=q,
            remain=sec,
            elapsed=720 * min(q, 4) + 300 * max(0, q - 4) - sec,
            hp=p["homeScore"],
            ap=p["awayScore"],
            sub=kind == "substitution",
            shot=p.get("pointsAttempted", 0) if p.get("shootingPlay") else 0,
            made=int(p.get("scoringPlay", False)),
            assist=ids[1] if "assists" in desc and len(ids) > 1 else None,
            kind=kind,
            transition="running" in desc,
            x=coord.get("x"),
            y=coord.get("y"),
        )


def zone(x, y, points):
    if x is None or y is None or not (0 <= x <= 50 and -6 <= y <= 94):
        return None
    if points == 3:
        return 3 if abs(x - 25) >= 21 and y <= 14 else 4
    if (x - 25) ** 2 + y**2 <= 16:
        return 0
    return 1 if abs(x - 25) <= 8 and y <= 14 else 2


def play_by_play(db, g, players, plays, at):
    gid = g["game_id"]
    teams = [g["home"], g["away"]]
    five = [[p["pid"] for p in players if p["starter"] and p["team"] == t] for t in teams]
    start = 0
    score = [0, 0]
    base = [0, 0]
    poss = [0.0, 0.0]
    last_change = -100

    def close(t):
        nonlocal base, start, poss
        if t <= start:
            return
        if all(len(set(line)) == 5 for line in five):
            put(
                db,
                "stints",
                at,
                game_id=gid,
                start=start,
                stop=t,
                home5=",".join(five[0]),
                away5=",".join(five[1]),
                hposs=max(0, poss[0]),
                aposs=max(0, poss[1]),
                hp=score[0] - base[0],
                ap=score[1] - base[1],
                margin=base[0] - base[1],
            )
        start = t
        base = score[:]
        poss = [0.0, 0.0]

    for i, p in enumerate(plays):
        t = p["elapsed"]
        ids = p["ids"]
        tm = p["team"]
        margin = score[0] - score[1]
        if tm in teams:
            s = teams.index(tm)
            if p["sub"] and len(ids) >= 2:
                close(t)
                if ids[1] in five[s] and ids[0] not in five[s]:
                    five[s][five[s].index(ids[1])] = ids[0]
            k = p["kind"]
            if "foul" in k:
                put(
                    db,
                    "fouls",
                    at,
                    game_id=gid,
                    seq=i,
                    team=tm,
                    remaining=2880 - t if p["period"] <= 4 else p["remain"],
                    deficit=margin if s else -margin,
                    kind=k,
                )
            if p["shot"] in (2, 3) and ids:
                z = zone(p["x"], p["y"], p["shot"])
                if z is not None:
                    put(
                        db,
                        "shots",
                        at,
                        game_id=gid,
                        seq=i,
                        pid=ids[0],
                        team=tm,
                        x=p["x"],
                        y=p["y"],
                        zone=z,
                        made=p["made"],
                        assist=p["assist"],
                        elapsed=t,
                        margin=margin,
                        transition_play=int(p["transition"] or 0 < t - last_change <= 7),
                    )
                poss[s] += 1
            elif "free throw" in k:
                poss[s] += 0.44
            elif "offensive rebound" in k:
                poss[s] -= 1
            elif "turnover" in k:
                poss[s] += 1
            if "defensive rebound" in k or "turnover" in k or p["made"]:
                last_change = t
        score = [p["hp"], p["ap"]]
    close(t if plays else 0)


def final(db, g, doc, at, cdn=None):
    gid = g["game_id"]
    if g["status"] != "final" or not doc.get("header", {}).get("competitions", [{}])[0].get(
        "status", {}
    ).get("type", {}).get("completed"):
        return False
    if str(doc["header"]["id"]) != gid:
        raise ValueError("summary/game mismatch")
    if one(db, "select 1 from results where game_id=?", gid):
        return True
    players = list(athletes(doc))
    if not players:
        return False
    plays = list(events(doc))
    if cdn:
        from .nba_cdn import enrich

        plays = enrich(cdn, players, plays)
    for p in players:
        put(db, "player_games", at, game_id=gid, **p)
    play_by_play(db, g, players, plays, at)
    end = next(
        (
            p.get("wallclock")
            for p in reversed(doc.get("plays", []))
            if p.get("wallclock") and "end" in p["type"]["text"].lower()
        ),
        None,
    )
    end = stamp(end) if end and instant(g["tip_utc"]) < instant(end) <= instant(at) else stamp(at)
    refs = [p.get("displayName") for p in doc.get("gameInfo", {}).get("officials", [])]
    if len(refs) >= 3:
        put(
            db,
            "referee_assignments",
            at,
            game_id=gid,
            chief=refs[0],
            second=refs[1],
            third=refs[2],
            source="box",
        )
    coaches = []
    summary = {}
    for tm in (g["home"], g["away"]):
        r = one(
            db,
            "SELECT coach FROM rosters WHERE team=? AND fetched_at<? ORDER BY fetched_at DESC LIMIT 1",
            tm,
            g["tip_utc"],
        )
        coaches.append(r.get("coach"))
        stats = {
            k: sum(p[k] for p in players if p["team"] == tm)
            for k in (
                "minutes",
                "fg",
                "fga",
                "three",
                "tpa",
                "ft",
                "fta",
                "orb",
                "drb",
                "tov",
                "pf",
                "pts",
                "ast",
                "stl",
                "blk",
            )
        }
        stats["poss"] = stats["fga"] + 0.44 * stats["fta"] + stats["tov"] - stats["orb"]
        summary[tm] = stats
    db.execute(
        "UPDATE games SET ended_at=?,home_coach=?,away_coach=? WHERE game_id=?", (end, *coaches, gid)
    )
    odds.save(db, gid, doc, at, True)
    put(db, "results", at, game_id=gid, hp=g["hp"], ap=g["ap"], stats=dump(summary))
    return True


def roster(db, code, doc, depth, at):
    coaches = doc.get("coach") or [{}]
    name = " ".join(coaches[0].get(k, "") for k in ("firstName", "lastName")).strip() or None
    rank = {}
    for chart in (depth or {}).get("depthchart", []):
        for position in chart["positions"].values():
            for i, a in enumerate(position.get("athletes", [])):
                rank[str(a["id"])] = min(i + 1, rank.get(str(a["id"]), 99))
    for a in doc.get("athletes", []):
        put(
            db,
            "rosters",
            at,
            pid=str(a["id"]),
            name=a["displayName"],
            pos=a.get("position", {}).get("abbreviation", ""),
            team=code,
            age=a.get("age"),
            depth=rank.get(str(a["id"])),
            coach=name,
        )


def injuries(db, doc, ids, at):
    byid = {str(v): k for k, v in ids.items()}
    for group in doc.get("injuries", []):
        code = byid.get(str(group["id"]))
        if not code:
            continue
        put(db, "injury_snapshots", at, team=code, pid="", name="", status="batch", note="")
        names = {
            norm(r["name"]): r["pid"]
            for r in rows(
                db,
                "SELECT name,pid FROM rosters WHERE team=? AND fetched_at<=? ORDER BY fetched_at",
                code,
                at,
            )
        }
        for entry in group["injuries"]:
            p = entry.get("athlete", {})
            name = p.get("displayName", "")
            if name:
                put(
                    db,
                    "injury_snapshots",
                    at,
                    team=code,
                    pid=str(p.get("id") or names.get(norm(name), "")),
                    name=name,
                    status=entry["status"],
                    note=entry.get("shortComment", ""),
                )
