import re
from datetime import date

from bs4 import BeautifulSoup

from ..config import CITY, et_day
from ..db import games, put

URL = "https://official.nba.com/referee-assignments/"


def parse(html, day):
    doc = BeautifulSoup(html, "html.parser")
    text = doc.get_text(" ", strip=True).split("G League Referee Assignments")[0]
    d = date.fromisoformat(day)
    heading = re.search(r"\b[A-Z][a-z]+ \d{1,2}, \d{4}", text)
    if not heading or heading[0] != f"{d:%B} {d.day}, {d.year}":
        return {}
    result = {}
    for tr in doc.select("tr"):
        cells = [
            re.sub(r"\s*\(#?\d+\)", "", c.get_text(" ", strip=True)).strip() for c in tr.select("td")
        ]
        if len(cells) < 4 or "@" not in cells[0]:
            continue
        key = tuple(CITY.get(s.strip()) for s in cells[0].split("@"))
        if None not in key and all(cells[1:4]):
            result[key] = cells[1:4]
    return result


def save(db, html, at):
    day = et_day(at)
    refs = parse(html, day)
    for g in games(db, day):
        crew = refs.get((g["away"], g["home"]))
        if crew and at < g["tip_utc"]:
            put(
                db,
                "referee_assignments",
                at,
                game_id=g["game_id"],
                chief=crew[0],
                second=crew[1],
                third=crew[2],
                source="official",
            )
