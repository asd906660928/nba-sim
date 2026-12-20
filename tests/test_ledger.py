import pytest

from nba_sim.config import stamp
from nba_sim.db import connect, put
from nba_sim.ledger import add, entries, groups, paper, remove, settle, settle_one


@pytest.mark.parametrize(
    "market,pick,line,odds,expected",
    [
        ("spread", "NYK", 5, -110, ("push", 0)),
        ("spread", "BOS", -3, -110, ("win", 4.55)),
        ("total", "under", 211, 2.10, ("loss", -5)),
        ("total", "over", 210, 2.1, ("win", 5.5)),
        ("ml", "BOS", 0, 140, ("win", 7)),
        ("ml", "NYK", 0, -130, ("loss", -5)),
    ],
)
def test_payout(market, pick, line, odds, expected):
    assert (
        settle_one(dict(market=market, pick=pick, line=line, odds=odds, stake=5), "BOS", "NYK", 110, 105)
        == expected
    )


def test_isolation(tmp_path):
    db = connect(tmp_path / "data" / "nba.db")
    now = stamp()
    g = dict(game_id="g", day=now[:10], home="BOS", away="NYK", tip_utc=now, status="final")
    put(db, "games", now, **g)
    args = (db, now[:10], "NY@BOS", "ml", "NYK", 0, -110)
    with pytest.raises(ValueError):
        add(*args, 15)
    assert add(*args, 5) == add(*args, 5)
    assert len(entries(db, True)) == 1
    assert not db.execute("select * from main.sqlite_master where name='user_bets'").fetchone()
    paper(db, g, dict(margin=5, total=210), dict(spread=-2, total=214), now)
    put(db, "results", now, game_id="g", hp=105, ap=99)
    settle(db)
    settle(db)
    assert entries(db, True)[0]["net"] == -5
    assert groups(entries(db))["全部"]["n"] == 2
    assert groups(entries(db))["总分差距 ≥4"]["net"] == 4.55
    remove(db, 1)
    assert not entries(db, True)
