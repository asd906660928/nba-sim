import json
import re
import unicodedata
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")
UTC = timezone.utc
CODES = dict(GS="GSW", NY="NYK", NO="NOP", SA="SAS", UTAH="UTA", WSH="WAS", PHO="PHX", BRK="BKN")
CITIES = "Atlanta|Boston|Brooklyn|Charlotte|Chicago|Cleveland|Dallas|Denver|Detroit|Golden State|Houston|Indiana|LA Clippers|LA Lakers|Memphis|Miami|Milwaukee|Minnesota|New Orleans|New York|Oklahoma City|Orlando|Philadelphia|Phoenix|Portland|Sacramento|San Antonio|Toronto|Utah|Washington".split(
    "|"
)
TEAMS = "ATL BOS BKN CHA CHI CLE DAL DEN DET GSW HOU IND LAC LAL MEM MIA MIL MIN NOP NYK OKC ORL PHI PHX POR SAC SAS TOR UTA WAS".split()
CITY = dict(zip(CITIES, TEAMS)) | {"Los Angeles Lakers": "LAL", "Los Angeles Clippers": "LAC"}
FOOTER = "盘口数据只用于模型评估与对照，不构成投注建议。"


def team(code):
    code = code.upper().strip()
    return CODES.get(code, code)


def norm(s):
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return re.sub("[^a-z0-9]", "", re.sub(r"\b(jr|sr|ii|iii|iv)\.?$", "", s))


def instant(value):
    if isinstance(value, str):
        value = datetime.fromisoformat(value)
    if value.tzinfo is None:
        raise ValueError("timezone required")
    return value.astimezone(UTC)


def stamp(value=None):
    return instant(value or datetime.now(UTC)).isoformat(timespec="seconds")


def et_day(value=None):
    return instant(value or datetime.now(UTC)).astimezone(ET).date().isoformat()


def shift(day, n):
    return (date.fromisoformat(day) + timedelta(days=n)).isoformat()


def days(start, end):
    while start <= end:
        yield start
        start = shift(start, 1)


def season(day):
    return str(int(day[:4]) - (int(day[5:7]) < 9)) + "-10-01"


def dump(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"), allow_nan=False, sort_keys=True)
