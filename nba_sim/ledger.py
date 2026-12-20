import math
from collections import defaultdict
from pathlib import Path

from .config import stamp, team
from .db import one, rows
from .evaluate import hit
from .market import decimal


def attach(db, path=None, create=False):
    if any(x["name"] == "personal" for x in db.execute("pragma database_list")):
        return True
    if path is None:
        src = db.execute("pragma database_list").fetchone()["file"]
        if not src:
            return False
        path = Path(src).parent.parent / "private" / "bets.db"
    path = Path(path)
    if not create and not path.exists():
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    db.execute("attach database ? as personal", (str(path),))
    db.execute("""CREATE TABLE IF NOT EXISTS personal.user_bets(
        id INTEGER PRIMARY KEY, game_id TEXT NOT NULL, market TEXT, pick TEXT, line REAL, odds REAL,
        stake INT CHECK(stake IN (5,10)),outcome TEXT,net REAL,fetched_at TEXT NOT NULL,
        UNIQUE(game_id,market,pick,line,odds,stake))""")
    return True


def settle_one(b, home, away, hp, ap):
    if b["market"] == "total":
        v = (hp + ap - b["line"]) * (1 if b["pick"] == "over" else -1)
    else:
        v = (hp - ap) * (1 if b["pick"] == home else -1) + (b["line"] if b["market"] == "spread" else 0)
    if v == 0:
        return "push", 0.0
    if v < 0:
        return "loss", -b["stake"]
    return "win", round(b["stake"] * (decimal(b["odds"]) - 1), 2)


def add(db, day, game, market, pick, line, odds, stake):
    away, home = map(team, game.split("@"))
    g = one(db, "select * from games where day=? and home=? and away=?", day, home, away)
    if not g:
        raise ValueError("该日没有匹配的比赛")
    if stake not in (5, 10) or market not in ("spread", "total", "ml"):
        raise ValueError("金额或类型无效")
    pick = pick.lower() if market == "total" else team(pick)
    if pick not in (("over", "under") if market == "total" else (home, away)):
        raise ValueError("方向与市场不匹配")
    decimal(odds)
    if market == "ml":
        line = 0.0
    if line is None or not math.isfinite(line):
        raise ValueError("需要有效盘口")
    if not attach(db, create=True):
        raise ValueError("需要本地账本")
    values = (g["game_id"], market, pick, line, odds, stake)
    db.execute(
        """insert or ignore into personal.user_bets(game_id,market,pick,line,odds,stake,fetched_at)
       values(?,?,?,?,?,?,?)""",
        (*values, stamp()),
    )
    settle(db)
    return one(
        db,
        "select id from personal.user_bets where game_id=? and market=? and pick=? and line=? and odds=? and stake=?",
        *values,
    )["id"]


def remove(db, identifier):
    if attach(db):
        db.execute("delete from personal.user_bets where id=?", (identifier,))


def paper(db, g, model, quote, at):
    for market, edge, choices, keys in (
        (
            "spread",
            model["margin"] + (quote.get("spread") or 0),
            (g["home"], g["away"]),
            ("home_odds", "away_odds"),
        ),
        (
            "total",
            model["total"] - (quote.get("total") or 0),
            ("over", "under"),
            ("over_odds", "under_odds"),
        ),
    ):
        if quote.get(market) is None or not edge:
            continue
        side = int(edge < 0)
        line = quote[market] * (-1 if market == "spread" and side else 1)
        odds = quote.get(keys[side]) or -110
        try:
            decimal(odds)
        except ValueError:
            odds = -110
        db.execute(
            """INSERT INTO paper_bets(game_id,market,pick,line,odds,stake,gap,fetched_at)
          VALUES(?,?,?,?,?,5,?,?) ON CONFLICT(game_id,market) DO UPDATE SET pick=excluded.pick,
          line=excluded.line,odds=excluded.odds,gap=excluded.gap,fetched_at=excluded.fetched_at
          WHERE paper_bets.outcome IS NULL AND excluded.fetched_at>=paper_bets.fetched_at
          AND NOT EXISTS(SELECT 1 FROM predictions WHERE game_id=excluded.game_id AND locked=1)""",
            (g["game_id"], market, choices[side], line, odds, abs(edge), at),
        )


def settle(db):
    tables = ["paper_bets"]
    if attach(db):
        tables.append("personal.user_bets")
    for table in tables:
        for r in rows(
            db,
            f"""select b.rowid as ref,b.*,g.home,g.away,r.hp,r.ap from {table} b
             join games g using(game_id) join results r using(game_id) where b.outcome is null and g.status='final'""",
        ):
            outcome, net = settle_one(r, r["home"], r["away"], r["hp"], r["ap"])
            db.execute(f"update {table} set outcome=?,net=? where rowid=?", (outcome, net, r["ref"]))


def entries(db, personal=False):
    if personal and not attach(db):
        return []
    table = "personal.user_bets" if personal else "paper_bets"
    return rows(
        db,
        f"""select b.*,g.day,g.away||'@'||g.home as game from {table} b join games g using(game_id)
        order by g.tip_utc desc,b.rowid desc""",
    )


def totals(items):
    resolved = [x for x in items if x["outcome"]]
    monthly = defaultdict(float)
    for x in resolved:
        monthly[x["day"][:7]] += x["net"]
    return dict(
        n=len(resolved),
        net=round(sum(monthly.values()), 2),
        months={k: round(v, 2) for k, v in monthly.items()},
        hit=hit({"push": 0.5, "loss": 0.0, "win": 1.0}[r["outcome"]] for r in resolved),
    )


def groups(items):
    return {
        "全部": totals(items),
        "让分差距 ≥3": totals([r for r in items if r["market"] == "spread" and r["gap"] >= 3]),
        "总分差距 ≥4": totals([r for r in items if r["market"] == "total" and r["gap"] >= 4]),
    }
