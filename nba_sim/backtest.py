import hashlib
import json
from datetime import timedelta
from pathlib import Path

from .calibrate import update
from .config import FOOTER, days, dump, instant, season, shift, stamp
from .db import one, rows
from .evaluate import evaluate, text_report
from .features import build
from .market import comparison
from .parameters import initial, revision
from .pipeline import forecast


def minute_errors(db, gid, model):
    actual = {
        p["pid"]: p["minutes"]
        for p in rows(db, "select pid,minutes from player_games where game_id=?", gid)
    }
    sim = {k: p["mean"]["minutes"] for k, p in model["players"].items()}
    return [
        abs(actual.get(k, 0) - sim.get(k, 0))
        for k in sorted(set(actual) | set(sim))
        if actual.get(k, 0) > 0 or sim.get(k, 0) > 0
    ]


def walk(db, start, end, n=5000, directory="reports"):
    if start > end or season(start) != season(end):
        raise ValueError("请选择同一赛季内的日期")
    first = one(
        db, "select min(day) d from games where day>=? and day<=? and status='final'", season(start), end
    )["d"]
    if not first:
        raise ValueError("缺少已完赛数据")
    out = Path(directory)
    out.mkdir(exist_ok=True, parents=True)
    begin = max(start, shift(first, 14))
    rev = revision()
    params = initial()
    samples = []
    versions = []
    skipped = []
    ledger = []
    days_report = []
    warm = one(
        db, "select count(*) n from games where day>=? and day<? and status='final'", first, begin
    )["n"]
    for day in days(begin, end):
        fixtures = rows(
            db,
            "select game_id,day,home,away,tip_utc from games where day=? and status='final' order by tip_utc,game_id",
            day,
        )
        if not fixtures:
            continue
        at = stamp(instant(fixtures[0]["tip_utc"]) - timedelta(minutes=1))
        f = build(db, at, archive=True, half_life=params["half_life"])
        version = hashlib.sha256((rev + day + dump(params)).encode()).hexdigest()[:16]
        versions.append(dict(day=day, params=params, version=version, git_commit=rev, as_of=at))
        frozen = []
        for g in fixtures:
            try:
                record = forecast(db, g, f, version, "main", params, at, n, False)
            except ValueError as exc:
                skipped.append([g["game_id"], str(exc)])
                continue
            frozen.append((g, record))
        # All forecasts for D are serialized before D's scores or closing quotes are read.
        daily = []
        for g, r in frozen:
            gid = g["game_id"]
            actual = one(
                db,
                "select r.*,g.ended_at from results r join games g using(game_id) where game_id=?",
                gid,
            )
            if not actual:
                skipped.append([gid, "无完赛记录"])
                continue
            model = json.loads(r["pure"])
            opening, close = comparison(db, gid)
            minutes = minute_errors(db, gid, model)
            model.pop("players")
            row = dict(
                **g,
                model=model,
                opening=opening,
                close=close,
                current=json.loads(r["context"])["current"],
                available_open=json.loads(r["context"])["opening"],
                hp=actual["hp"],
                ap=actual["ap"],
                minute_errors=minutes,
                actual=json.loads(actual["stats"]),
                locked=True,
                created_at=at,
                offsets=params["offsets"],
                ended_at=actual["ended_at"],
            )
            daily.append(row)
            ledger.append(
                dict(
                    game_id=gid,
                    day=day,
                    version=version,
                    home=g["home"],
                    away=g["away"],
                    home_mean=model["home"],
                    away_mean=model["away"],
                    win=model["win"],
                    actual=[row["hp"], row["ap"]],
                    opening=opening.get("spread"),
                    close=close.get("spread"),
                    open_total=opening.get("total"),
                    close_total=close.get("total"),
                    seed=model["seed"],
                    as_of=at,
                    available_open_id=r["open_id"],
                )
            )
        if not daily:
            continue
        samples.extend(daily)
        cutoff = stamp(instant(day + "T12:00:00+00:00") + timedelta(days=1))
        available = [s for s in samples if s["ended_at"] <= cutoff]
        changes = {}
        if available:
            params, changes = update(params, available, day)
        daily_stats = evaluate(daily, 500)
        days_report.append(
            dict(
                day=day,
                n=len(daily),
                changes=changes,
                accuracy=daily_stats["accuracy"],
                brier=daily_stats["brier"],
            )
        )
        print(day, len(samples), flush=True)
    report = dict(
        metrics=evaluate(samples),
        start=begin,
        end=end,
        warm=warm,
        skipped=skipped,
        days=days_report,
        versions=versions,
        params=params,
        forecasts=ledger,
        git_commit=rev,
        n_sim=n,
    )
    (out / "backtest.json").write_text(dump(report), encoding="utf8")
    note = f"""# 赛季滚动前推报告

{begin} 至 {end}（美东），每场 {n:,} 次。前 14 天及指定范围以前共 {warm} 场用于预热。跳过 {len(skipped)} 场。代码版本 {rev[:12]}。

按完场时间重建历史事实，使用各日首场前一分钟的共同截点。赛后补录的初盘、收盘只做赛后对照。无当时快照的伤病、名单、裁判及盘口均不回填进预测。历史前推与线上锁定记录分开存储。

{text_report(report["metrics"])}

## 逐日前推记录

|日期|场次|胜负命中率与区间|Brier|
|---|---:|---|---:|
"""
    from .evaluate import show_hit

    for d in days_report:
        note += f"|{d['day']}|{d['n']}|{show_hit(d['accuracy'])}|{d['brier']:.4f}|\n"
    (out / "backtest.md").write_text(note + "\n" + FOOTER + "\n", encoding="utf8")
    return report
