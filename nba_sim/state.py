"""Release snapshots are restricted to the public sports database."""

import argparse
import gzip
import shutil
import sqlite3
from pathlib import Path

PUBLIC = set(
    "games player_games shots stints fouls injury_snapshots rosters referee_assignments line_snapshots results model_versions predictions calibration_runs paper_bets sync_log tracking tasks".split()
)


def validate(db):
    names = {
        r[0]
        for r in db.execute(
            "SELECT name FROM main.sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
        )
    }
    if not names or names - PUBLIC:
        raise ValueError(f"Unexpected tables: {names - PUBLIC}")
    if (
        db.execute("pragma integrity_check").fetchone()[0] != "ok"
        or db.execute("pragma foreign_key_check").fetchone()
    ):
        raise ValueError("bad snapshot")


def pack(path="data/nba.db", dest="data/nba.db.gz"):
    if not Path(path).is_file():
        raise FileNotFoundError(path)
    src = sqlite3.connect(path)
    validate(src)
    # VACUUM INTO exports only main, without attached personal records or free pages.
    tmp = Path(dest).with_suffix(".export")
    if tmp.exists():
        raise FileExistsError(tmp)
    try:
        src.execute("vacuum main into ?", (str(tmp),))
        with tmp.open("rb") as f, gzip.open(dest, "wb", compresslevel=5) as out:
            shutil.copyfileobj(f, out)
    finally:
        src.close()
        tmp.unlink(missing_ok=True)


def restore(path="data/nba.db", source="data/nba.db.gz"):
    path = Path(path)
    if path.exists():
        raise FileExistsError(path)
    path.parent.mkdir(exist_ok=True, parents=True)
    tmp = path.with_suffix(".import")
    try:
        with gzip.open(source, "rb") as f, tmp.open("xb") as out:
            shutil.copyfileobj(f, out)
        db = sqlite3.connect(tmp)
        try:
            validate(db)
        finally:
            db.close()
        tmp.rename(path)
    finally:
        tmp.unlink(missing_ok=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("operation", choices=["pack", "restore"])
    args = parser.parse_args()
    (pack if args.operation == "pack" else restore)()
