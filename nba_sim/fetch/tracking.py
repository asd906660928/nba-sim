import logging
import os

from ..config import dump, season, team
from ..db import put

URL = "https://stats.nba.com/stats/leaguedashptstats"


def sync_tracking(db, feed, day):
    if os.getenv("NBA_TRACKING") != "1":
        return 0
    year = int(season(day)[:4])
    url = (
        URL
        + f"?LeagueID=00&Season={year}-{(year + 1) % 100:02}&SeasonType=Regular%20Season&PerMode=PerGame&PlayerOrTeam=Team&PtMeasureType=Drives&DateTo={day[5:7]}%2F{day[8:]}%2F{day[:4]}"
    )
    try:
        data, at = feed.get(url, tries=1)
        if not data:
            return 0
        table = data["resultSets"][0]
        count = 0
        for values in table["rowSet"]:
            row = dict(zip(table["headers"], values))
            code = row.get("TEAM_ABBREVIATION")
            if code and "DRIVES" in row:
                count += put(db, "tracking", at, team=team(code), stats=dump(row)).rowcount
        return count
    except (ValueError, KeyError, TypeError, IndexError, OSError) as exc:
        logging.warning("Tracking unavailable: %s", exc)
        return 0
