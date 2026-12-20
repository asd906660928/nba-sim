import logging

from ..config import days, et_day, stamp
from ..db import lock, one, rows
from . import espn, nba_cdn, referees
from .http import Feed


def sync(db, start, end, live=True, feed=None):
    feed = feed or Feed(db)
    mapping = nba_cdn.schedule(feed)
    missing = []
    for day in days(start, end):
        doc, at = feed.get(espn.BASE + "scoreboard?dates=" + day.replace("-", ""))
        if not doc or "events" not in doc:
            missing.append(day)
            continue
        with db:
            teams = espn.board(db, doc, at, mapping)
            lock(db, stamp())
        pending = rows(
            db,
            "SELECT * FROM games WHERE day=? AND status='final' AND game_id NOT IN (SELECT game_id FROM results)",
            day,
        )
        for g in pending:
            data, t = feed.get(espn.BASE + "summary?event=" + g["game_id"])
            extra = nba_cdn.details(feed, g["nba_id"])
            with db:
                if not data or not espn.final(db, g, data, t, extra):
                    missing.append(g["game_id"])
        if live and day == et_day() and teams:
            html, t = feed.get(referees.URL, html=True)
            if html:
                referees.save(db, html, t)
            if mapping:
                doc, t = feed.get(nba_cdn.BASE + "liveData/odds/odds_todaysGames.json")
                nba_cdn.lines(db, doc, t)
            for tm, tid in teams.items():
                if one(
                    db,
                    "select 1 from rosters where team=? and julianday(fetched_at)>=julianday(?)-0.25 limit 1",
                    tm,
                    stamp(),
                ):
                    continue
                doc, t = feed.get(espn.BASE + f"teams/{tid}/roster")
                if doc:
                    depth, t = feed.get(espn.BASE + f"teams/{tid}/depthcharts")
                    espn.roster(db, tm, doc, depth, t)
            doc, t = feed.get(espn.BASE + "injuries")
            if doc:
                espn.injuries(db, doc, teams, t)
        db.commit()
    if missing:
        logging.warning("Incomplete dates/games: %s", missing)
    return missing
