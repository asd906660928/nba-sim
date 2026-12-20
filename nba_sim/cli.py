import argparse

from .config import et_day, season, shift, stamp
from .db import connect, lock, one
from .fetch.sync import sync


def main():
    p = argparse.ArgumentParser(prog="nba-sim")
    p.add_argument("--db", default="data/nba.db")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status")
    s = sub.add_parser("sync")
    s.add_argument("--start")
    s.add_argument("--end", default=et_day())
    s.add_argument("--season", action="store_true")
    for name in ["pregame", "postgame"]:
        task = sub.add_parser(name)
        task.add_argument("--date", required=True)
        if name == "pregame":
            task.add_argument("--run-type", choices=["main", "refresh"], default="main")
    s = sub.add_parser("simulate")
    s.add_argument("--game", required=True)
    b = sub.add_parser("backtest")
    b.add_argument("--start", required=True)
    b.add_argument("--end", required=True)
    b = sub.add_parser("bet").add_subparsers(dest="operation", required=True)
    b.add_parser("list")
    b.add_parser("remove").add_argument("--id", type=int, required=True)
    add = b.add_parser("add")
    add.add_argument("--date", required=True)
    add.add_argument("--game", required=True)
    add.add_argument("--market", choices=["ml", "spread", "total"], required=True)
    add.add_argument("--pick", required=True)
    add.add_argument("--line", type=float)
    add.add_argument("--odds", type=float, required=True)
    add.add_argument("--stake", type=int, choices=[5, 10], required=True)
    rep = sub.add_parser("report")
    rep.add_argument("--date", required=True)
    rep.add_argument("--private", action="store_true")
    sub.add_parser("daily")
    # Commands
    a = p.parse_args()
    db = connect(a.db)
    with db:
        lock(db, stamp())
    if a.cmd == "sync":
        start = a.start or (season(a.end) if a.season else shift(a.end, -1))
        if sync(db, start, a.end):
            raise SystemExit("同步不完整，可重复执行补抓")
    elif a.cmd == "status":
        for name in (
            "games",
            "results",
            "shots",
            "stints",
            "predictions",
            "calibration_runs",
            "line_snapshots",
        ):
            print(name, one(db, f"select count(*) as n from {name}")["n"])
    elif a.cmd in ("pregame", "postgame"):
        from .pipeline import postgame, pregame

        print(pregame(db, a.date, a.run_type) if a.cmd == "pregame" else postgame(db, a.date))
    elif a.cmd == "simulate":
        import json

        from .engine.montecarlo import simulate
        from .features import build, matchup
        from .parameters import current, register

        g = one(
            db,
            "SELECT * FROM games WHERE game_id=? OR (day=? AND away||'@'||home=?)",
            a.game,
            et_day(),
            a.game.upper(),
        )
        if not g:
            raise SystemExit("未找到比赛")
        at = stamp()
        if g["status"] != "scheduled" or g["tip_utc"] <= at:
            record = one(
                db,
                "select pure from predictions where game_id=? and locked=1 order by created_at desc,id desc limit 1",
                g["game_id"],
            )
            if not record:
                raise SystemExit("已开赛且无锁定的预测，请使用回测")
            print(record["pure"])
        else:
            params = current(db, at)
            m = matchup(build(db, at), g, at)
            print(
                json.dumps(
                    simulate(m, register(db, params, at, "单场模拟"), "main", params)[0],
                    ensure_ascii=False,
                    indent=2,
                )
            )
    elif a.cmd == "backtest":
        from .backtest import walk

        print(walk(db, a.start, a.end)["metrics"]["n"])
    elif a.cmd == "bet":
        from . import ledger

        if a.operation == "list":
            ledger.settle(db)
            for r in ledger.entries(db, True):
                print(r)
        elif a.operation == "remove":
            ledger.remove(db, a.id)
        else:
            print(ledger.add(db, a.date, a.game, a.market, a.pick, a.line, a.odds, a.stake))
    elif a.cmd == "report":
        from .report import render

        print(render(db, a.date, a.private))
    elif a.cmd == "daily":
        from .daily import tick

        tick(db)
    # Dispatch
    db.commit()
    db.close()
