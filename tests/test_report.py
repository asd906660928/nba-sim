from bs4 import BeautifulSoup

from nba_sim.config import FOOTER, et_day, stamp
from nba_sim.db import connect, put
from nba_sim.ledger import attach
from nba_sim.report import NAV, render


def test_pages_and_privacy(tmp_path):
    db = connect(tmp_path / "data" / "nba.db")
    attach(db, create=True)
    put(
        db,
        "games",
        stamp(),
        game_id="1",
        day=et_day(),
        home="BOS",
        away="UTA",
        tip_utc=stamp(),
        status="scheduled",
    )
    db.execute(
        "insert into personal.user_bets(game_id,market,pick,line,odds,stake,fetched_at) values('1','ml','PRIVATE_SENTINEL',0,2,5,?)",
        (stamp(),),
    )
    site = render(db, et_day(), destination=tmp_path / "site", reports=tmp_path / "reports")
    for page in NAV:
        doc = BeautifulSoup((site / (page + ".html")).read_text("utf8"), "html.parser")
        assert doc.footer and FOOTER in doc.footer.text
        assert len(doc.select("nav a")) == 7
    for p in site.iterdir():
        assert "PRIVATE_SENTINEL" not in p.read_text("utf8")
    path = render(db, et_day(), True, tmp_path / "private" / "site", tmp_path / "reports")
    assert "PRIVATE_SENTINEL" in (path / "ledger.html").read_text("utf8")
