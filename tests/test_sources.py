from nba_sim.config import et_day, stamp, team
from nba_sim.db import connect, one, put
from nba_sim.fetch.espn import injuries, zone
from nba_sim.fetch.odds import save
from nba_sim.fetch.referees import parse


def test_time_and_codes():
    assert list(map(team, "GS NY NO SA UTAH WSH".split())) == "GSW NYK NOP SAS UTA WAS".split()
    assert et_day("2026-07-02T04:00Z") == "2026-07-02"
    assert et_day("2026-01-02T04:00Z") == "2026-01-01"
    assert stamp("2026-07-02T00:00-04:00") == stamp("2026-07-02T04:00Z")


def test_date_guard():
    html = "December 1, 2026<table><tr><td>Miami @ Boston</td><td>A (#8)</td><td>B</td><td>C</td></tr></table>"
    assert parse(html, "2026-12-02") == {}
    assert parse(html, "2026-12-01")["MIA", "BOS"] == ["A", "B", "C"]


def test_shots():
    assert zone(-214748364, 13, 2) is None
    assert [zone(*p) for p in [(25, 2, 2), (25, 10, 2), (13, 9, 2), (2, 5, 3), (25, 25, 3)]] == list(
        range(5)
    )


def test_final_odds():
    db = connect(":memory:")
    at = stamp()
    put(db, "games", at, game_id="1", day="2026-10-22", tip_utc=at)
    save(
        db,
        "1",
        {
            "pickcenter": [
                {
                    "provider": {"name": "Draft Kings"},
                    "pointSpread": {"away": {"open": {"line": "+3"}}},
                    "spread": 4,
                    "homeTeamOdds": {"favorite": True},
                }
            ]
        },
        at,
        True,
    )
    assert one(db, "select * from line_snapshots where kind='open'")["spread"] == -3
    assert one(db, "select * from line_snapshots where kind='close'")["spread"] == -4


def test_injury_name():
    db = connect(":memory:")
    at = stamp()
    put(db, "rosters", at, team="DEN", pid="2", name="Nikola Jokić")
    injuries(
        db,
        {
            "injuries": [
                {"id": "8", "injuries": [{"athlete": {"displayName": "Nikola Jokic"}, "status": "Out"}]}
            ]
        },
        {"DEN": "8"},
        at,
    )
    assert one(db, "select pid from injury_snapshots where status='Out'")["pid"] == "2"
