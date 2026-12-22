from .config import ET, dump, et_day, instant, season, shift, stamp
from .db import games, lock, one, put, rows
from .fetch.sync import sync
from .operations import execution, publish
from .pipeline import postgame, pregame
from .report import render


def plan(db, now):
    at = stamp(now)
    today = et_day(at)
    time = instant(at).astimezone(ET).strftime("%H:%M")
    due = {"main": [], "refresh": [], "postgame": []}
    for g in games(db, today):
        if g["status"] != "scheduled" or g["tip_utc"] <= at:
            continue
        gid = g["game_id"]
        existing = {
            r["run_type"] for r in rows(db, "SELECT run_type FROM predictions WHERE game_id=?", gid)
        }
        refs = one(
            db,
            "SELECT 1 FROM referee_assignments WHERE game_id=? AND source='official' AND fetched_at<=? AND fetched_at<?",
            gid,
            at,
            g["tip_utc"],
        )
        if "main" not in existing and time >= "10:30" and (refs or time >= "13:00"):
            due["main"].append(gid)
        left = (instant(g["tip_utc"]) - instant(at)).total_seconds() / 60.0
        if 30 <= left <= 60 and "refresh" not in existing:
            due["refresh"].append(gid)
    for day in (shift(today, -2), shift(today, -1), today):
        scheduled = [g for g in games(db, day) if g["status"] != "deferred"]
        if not scheduled or any(
            g["status"] != "final" or not g["ended_at"] or g["ended_at"] > at for g in scheduled
        ):
            continue
        if not one(db, "SELECT 1 FROM tasks WHERE day=? AND kind='postgame'", day):
            due["postgame"].append(day)
    return due


def tick(db):
    today = et_day()
    first = not one(db, "select 1 from results limit 1")
    start = season(today) if first else shift(today, -2)
    missing = sync(db, start, today)
    if missing:
        raise RuntimeError(f"Unresolved games/dates: {missing}")
    from .fetch.http import Feed
    from .fetch.tracking import sync_tracking

    sync_tracking(db, Feed(db), shift(today, -1))
    at = stamp()
    with db:
        lock(db, at)
    due = plan(db, at)
    for day in due["postgame"]:
        calibrated = postgame(db, day)
        with db:
            put(
                db,
                "tasks",
                stamp(),
                day=day,
                kind="postgame",
                detail=dump(dict(calibrated=calibrated, **execution())),
            )
    for kind in ("main", "refresh"):
        if due[kind]:
            n = pregame(db, today, kind, due[kind])
            with db:
                put(
                    db,
                    "tasks",
                    stamp(),
                    day=today,
                    kind=kind,
                    detail=dump(dict(ids=due[kind], completed=n, **execution())),
                )
    publish(db, today, "reports")
    render(db, today)
    from .dispatch import publish as publish_briefings

    publish_briefings(db, today)
    print(dump(due))
    return due
