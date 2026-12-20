import json
from collections import defaultdict
from dataclasses import dataclass

from ..config import et_day, season, stamp
from ..db import rows


@dataclass
class History:
    games: dict
    players: list
    shots: list
    stints: list
    fouls: list
    refs: dict
    rosters: dict
    injuries: dict
    assignments: dict
    as_of: str


def history(db, as_of, archive=False):
    at = stamp(as_of)
    day = et_day(at)
    clause = """FROM games g JOIN results r USING(game_id)
        WHERE g.day>=? AND g.day<? AND g.status='final' AND g.ended_at<=? AND g.tip_utc<g.ended_at"""
    args = [season(day), day, at]
    if not archive:
        clause += " AND r.fetched_at<=? AND g.fetched_at<=?"
        args.extend([at, at])
    records = rows(db, "SELECT g.*,r.stats " + clause + " ORDER BY g.tip_utc,g.game_id", *args)
    games = {g["game_id"]: dict(g, stats=json.loads(g["stats"])) for g in records}

    def facts(table, fields="*"):
        q = f"SELECT {fields} FROM {table} WHERE game_id IN (SELECT g.game_id " + clause + ")"
        if not archive:
            return rows(db, q + " AND fetched_at<=?", *args, at)
        return rows(db, q, *args)

    players = sorted(facts("player_games"), key=lambda p: games[p["game_id"]]["tip_utc"])
    refs = {
        r["game_id"]: [r[k] for k in ("chief", "second", "third")]
        for r in facts("referee_assignments")
        if r["source"] == "box"
    }

    def latest(table):
        batch = defaultdict(list)
        for x in rows(
            db,
            f"""SELECT a.* FROM {table} a JOIN
          (SELECT team,max(fetched_at) fetched_at FROM {table}
          WHERE fetched_at<=? AND julianday(fetched_at)>=julianday(?)-1 GROUP BY team)
          USING(team,fetched_at) ORDER BY team,pid""",
            at,
            at,
        ):
            batch[x["team"]].append(x)
        return dict(batch)

    assignments = {
        r["game_id"]: [r[k] for k in ("chief", "second", "third")]
        for r in rows(
            db,
            """select r.* from referee_assignments r join games g using(game_id)
        where r.source='official' and g.day=? and r.fetched_at<=? and r.fetched_at<g.tip_utc order by r.fetched_at""",
            day,
            at,
        )
    }
    # ESPN sometimes revises box scores without revising its play log.
    # Do not allocate unattributed corrections to a particular lineup.
    stints = facts("stints")
    totals = defaultdict(lambda: [0, 0])
    for s in stints:
        totals[s["game_id"]][0] += s["hp"]
        totals[s["game_id"]][1] += s["ap"]
    valid = {gid for gid, g in games.items() if totals[gid] == [g["hp"], g["ap"]]}
    return History(
        games,
        players,
        facts("shots", "game_id,pid,team,zone,made,transition_play,elapsed"),
        [s for s in stints if s["game_id"] in valid],
        facts("fouls", "game_id,team,remaining,deficit,kind"),
        refs,
        latest("rosters"),
        latest("injury_snapshots"),
        assignments,
        at,
    )
