import json

from .calibrate import update
from .config import dump, et_day, stamp
from .db import games, lock, one, put, rows
from .engine.montecarlo import simulate
from .features import build, matchup
from .parameters import current, register


def forecast(db, g, f, version, run_type, params, at, n=5000, details=True):
    match = matchup(f, g, at)
    pure, draws = simulate(match, version, run_type, params, n, details)
    context = dict(
        officials=match["officials"],
        crew=match["crew"],
        as_of=at,
        teams=[
            dict(
                team=t["team"],
                coach=t["coach"]["name"],
                pace=t["style"]["pace"],
                travel=t["travel"],
                injuries={p["name"]: p["status"] for p in t["players"] if p["available"] < 1},
                starters=[
                    p["name"]
                    for p in sorted(
                        t["players"], key=lambda p: -(p["start"] * 48 + p["weight"]) * p["available"]
                    )[:5]
                ],
            )
            for t in match["sides"]
        ],
    )
    blend, line_id, open_id = None, None, None
    from .market import anchor, movement, probabilities, snapshots

    op, cur = snapshots(db, g, at)
    other = snapshots(db, g, at, "NBA/%")
    if not op:
        op, cur = other
    previous = (
        one(
            db,
            "SELECT pure FROM predictions WHERE game_id=? AND created_at<=? ORDER BY created_at DESC LIMIT 1",
            g["game_id"],
            at,
        )
        if details
        else {}
    )
    context["movement"] = movement(op, cur, pure, other, json.loads(previous.get("pure", "{}")))
    context.update(opening=op, current=cur)
    pure.update(opening=probabilities(draws, op), current=probabilities(draws, cur))
    line_id, open_id = cur.get("id"), op.get("id")
    blend = anchor(match, version, params, pure, op, cur, run_type, n, details)
    return dict(
        pure=dump(pure),
        blend=dump(blend) if blend else None,
        context=dump(context),
        line_id=line_id,
        open_id=open_id,
    )


def pregame(db, day, run_type="main", ids=None, now=None, n=5000):
    at = stamp(now)
    if et_day(at) != day:
        raise ValueError("只可运行美东当日赛前预测")
    with db:
        lock(db, at)
    todo = [
        g
        for g in games(db, day)
        if g["tip_utc"] > at
        and g["status"] == "scheduled"
        and g["fetched_at"] <= at
        and (ids is None or g["game_id"] in ids)
        and not one(
            db, "SELECT 1 FROM predictions WHERE game_id=? AND run_type=?", g["game_id"], run_type
        )
    ]
    if not todo:
        return 0
    params = current(db, at)
    f = build(db, at, half_life=params["half_life"])
    version = register(db, params, at, "赛前参数快照")
    count = 0
    for g in todo:
        prediction = forecast(db, g, f, version, run_type, params, at, n)
        created = stamp(now)
        if created >= g["tip_utc"]:
            continue
        with db:
            count += put(
                db,
                "predictions",
                created,
                game_id=g["game_id"],
                model_version=version,
                run_type=run_type,
                created_at=created,
                **prediction,
            ).rowcount
            from .ledger import paper

            paper(
                db,
                g,
                json.loads(prediction["pure"]),
                json.loads(prediction["context"])["current"],
                created,
            )
    return count


def locked_samples(db, day, as_of, run_type=None):
    sql = """SELECT p.*,g.day,g.tip_utc,g.home,g.away,r.hp,r.ap,r.stats,v.params
      FROM predictions p JOIN games g USING(game_id) JOIN results r USING(game_id)
      JOIN model_versions v ON v.version=p.model_version
      WHERE p.locked=1 AND p.created_at<g.tip_utc AND g.day<=? AND g.status='final'
      AND r.fetched_at<=? AND g.ended_at<=? ORDER BY g.tip_utc,p.created_at,p.id"""
    out = {}
    for r in rows(db, sql, day, as_of, as_of):
        if run_type and r["run_type"] != run_type:
            continue
        r["model"] = json.loads(r.pop("pure"))
        r["actual"] = json.loads(r.pop("stats"))
        r["offsets"] = json.loads(r.pop("params"))["offsets"]
        from .market import comparison

        r["opening"], r["close"] = comparison(db, r["game_id"])
        r["available_open"] = json.loads(r.get("context") or "{}").get("opening", {})
        r["current"] = json.loads(r.get("context") or "{}").get("current", {})
        out[r["game_id"]] = r
    return list(out.values())


def postgame(db, day, now=None):
    at = stamp(now)
    with db:
        lock(db, at)
        from .ledger import settle

        settle(db)
        if one(db, "SELECT day FROM calibration_runs WHERE day=?", day):
            return False
        scheduled = [g for g in games(db, day) if g["status"] != "deferred"]
        if not scheduled or any(
            g["status"] != "final"
            or not one(db, "select 1 from results where game_id=? and fetched_at<=?", g["game_id"], at)
            for g in scheduled
        ):
            return False
        samples = locked_samples(db, day, at)
        daily = [r for r in samples if r["day"] == day]
        if not daily:
            return False
        params, changes = update(current(db, at), samples, day)
        from .backtest import minute_errors
        from .evaluate import evaluate

        for row in daily:
            row["minute_errors"] = minute_errors(db, row["game_id"], row["model"])
        metrics = evaluate(daily)
        version = register(db, params, at, "已锁定赛前预测的逐日校准", day)
        put(
            db,
            "calibration_runs",
            at,
            day=day,
            n=len(daily),
            metrics=dump(metrics),
            changes=dump(changes),
            version=version,
        )
        return True
