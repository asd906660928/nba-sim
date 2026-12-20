import sqlite3
from pathlib import Path

from .config import stamp


def connect(path="data/nba.db"):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=60)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA recursive_triggers=ON")
    db.executescript(Path(__file__).with_name("schema.sql").read_text(encoding="utf8"))
    return db


def rows(db, query, *params):
    return [dict(r) for r in db.execute(query, params)]


def one(db, query, *params):
    row = db.execute(query, params).fetchone()
    return dict(row) if row else {}


def put(db, table, at, **values):
    values["fetched_at"] = stamp(at)
    columns = ",".join(values)
    marks = ",".join("?" * len(values))
    return db.execute(
        f"INSERT INTO {table}({columns}) VALUES({marks}) ON CONFLICT DO NOTHING", tuple(values.values())
    )


def lock(db, now):
    db.execute(
        "UPDATE predictions SET locked=1 WHERE locked=0 AND game_id IN (SELECT game_id FROM games WHERE tip_utc<=? OR status!='scheduled')",
        (stamp(now),),
    )


def games(db, day):
    return rows(db, "SELECT * FROM games WHERE day=? ORDER BY tip_utc,game_id", day)
