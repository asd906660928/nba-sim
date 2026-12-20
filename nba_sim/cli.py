import argparse
from .config import et_day,season,shift,stamp
from .db import connect,one,lock
from .fetch.sync import sync
def main():
    p=argparse.ArgumentParser(prog="nba-sim")
    p.add_argument("--db",default="data/nba.db")
    sub=p.add_subparsers(dest="cmd",required=True)
    sub.add_parser("status")
    s=sub.add_parser("sync")
    s.add_argument("--start")
    s.add_argument("--end",default=et_day())
    s.add_argument("--season",action="store_true")
    # Commands
    a=p.parse_args()
    db=connect(a.db)
    with db:lock(db,stamp())
    if a.cmd=="sync":
        start=a.start or (season(a.end) if a.season else shift(a.end,-1))
        if sync(db,start,a.end):raise SystemExit("同步不完整，可重复执行补抓")
    elif a.cmd=="status":
        for name in ("games","results","shots","stints","predictions","calibration_runs","line_snapshots"):
            print(name,one(db,f"select count(*) as n from {name}")["n"])
    # Dispatch
    db.commit()
    db.close()
