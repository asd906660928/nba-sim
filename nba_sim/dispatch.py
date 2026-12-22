"""Public, dated reports. Previews never write to the official prediction database."""

import json
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path
from statistics import mean
from zoneinfo import ZoneInfo

from .config import FOOTER, TEAMS, instant, shift, stamp
from .db import one
from .evaluate import hit
from .market import snapshots
from .pipeline import pregame
from .report import fixtures, num, pair_pct, pct, signed

BJ = ZoneInfo("Asia/Shanghai")
NAMES = dict(
    zip(
        TEAMS,
        [
            "老鹰",
            "凯尔特人",
            "篮网",
            "黄蜂",
            "公牛",
            "骑士",
            "独行侠",
            "掘金",
            "活塞",
            "勇士",
            "火箭",
            "步行者",
            "快船",
            "湖人",
            "灰熊",
            "热火",
            "雄鹿",
            "森林狼",
            "鹈鹕",
            "尼克斯",
            "雷霆",
            "魔术",
            "76人",
            "太阳",
            "开拓者",
            "国王",
            "马刺",
            "猛龙",
            "爵士",
            "奇才",
        ],
        strict=True,
    )
)
LABELS = {"sim": "零点模拟", "live": "赛前跟踪", "review": "赛后复盘"}


def bj(t):
    return instant(t).astimezone(BJ).strftime("%m/%d %H:%M") if t else "—"


def row(*cells):
    return "|" + "|".join(map(str, cells)) + "|"


def table(header):
    return [row(*header), row(*(["---"] + ["---:"] * (len(header) - 1)))]


def label(g):
    return NAMES[g["home"]] + " vs " + NAMES[g["away"]]


def model(g, key):
    m = g.get(key)
    return m if m and (key == "pure" or m.get("converged")) else {}


def score(m):
    return f"{m['home']:.1f}–{m['away']:.1f}" if m else "—"


def grade(g, line):
    if g["status"] != "final" or g["hp"] is None or g["ap"] is None:
        return [None] * 3
    margin = g["hp"] - g["ap"]
    return [
        margin,
        margin + line["spread"] if line.get("spread") is not None else None,
        g["hp"] + g["ap"] - line["total"] if line.get("total") is not None else None,
    ]


def settlement(g, line):
    _, s, t = grade(g, line)

    def side(x, a, b):
        return "—" if x is None else a if x > 0 else b if x < 0 else "走"

    return side(s, NAMES[g["home"]], NAMES[g["away"]]) + " / " + side(t, "大", "小")


def line_text(q):
    return signed(q.get("spread")) + " / " + num(q.get("total"))


def qualified(g):
    return bool(
        g.get("locked")
        and g.get("created_at")
        and g["created_at"] < g["tip_utc"]
        and g["status"] == "final"
        and g["hp"] is not None
        and g["ap"] is not None
    )


def metric(gs, key, index):
    values = []
    for g in gs:
        if not qualified(g):
            continue
        m = model(g, key)
        p = [m.get("win"), m.get("current", {}).get("cover"), m.get("current", {}).get("over")][index]
        actual = grade(g, g["context"]["current"])[index]
        if p is not None and p != 0.5 and actual is not None:
            values.append(0.5 if actual == 0 else int((p - 0.5) * actual > 0))
    if not values:
        return "无样本"
    h = hit(values)
    return f"{sum(values):g}/{len(values)} · {h['rate']:.1%}（{h['low']:.2%}–{h['high']:.2%}）"


def review(db, gs):
    done = sum(g["status"] == "final" for g in gs)
    lines = [
        f"已完赛 {done}/{len(gs)} 场。仅统计终场且有赛前锁定预测的场次。方向按未舍入概率较高的一方判断，概率相等时跳过，走盘计半。",
        "",
    ]
    lines += table(["项目", "融合模型 · 95% Wilson 区间", "纯模型 · 95% Wilson 区间"])
    for i, name in enumerate(["胜负", "让分", "大小分"]):
        lines.append(row(name, metric(gs, "blend", i), metric(gs, "pure", i)))
    lines += ["", "−110 赔率下打平线为 52.38%。样本不足 300 场时，样本太小，不能说明有优势。", ""]
    valid = [g for g in gs if qualified(g) and model(g, "blend")]
    if valid:
        pred = mean(g["blend"]["total"] for g in valid)
        obs = mean(g["hp"] + g["ap"] for g in valid)
        lines += [
            f"共 {len(valid)} 场，融合模型平均总分 {pred:.1f}，实际 {obs:.1f}，平均偏差 {pred - obs:+.1f} 分。",
            "",
        ]
    lines += [
        "## 终场与盘口结算",
        "",
        "主队在前，盘口列依次为主队让分和总分线。结算按预测时盘口，归档收盘线仅作赛后对照。",
        "",
    ]
    lines += table(["主队 vs 客队", "融合预测", "终场", "预测时盘口", "赢盘方 / 大小", "归档收盘线"])
    for g in gs:
        close = one(
            db,
            "SELECT spread,total FROM line_snapshots WHERE game_id=? AND source='DraftKings' AND kind='close' ORDER BY fetched_at LIMIT 1",
            g["game_id"],
        )
        q = g["context"].get("current", {}) if qualified(g) else {}
        result = f"{g['hp']}–{g['ap']}" if grade(g, q)[0] is not None else "未完赛"
        lines.append(
            row(
                label(g),
                score(model(g, "blend")) if qualified(g) else "—",
                result,
                line_text(q),
                settlement(g, q),
                line_text(close),
            )
        )
    return lines


def snapshot_label(g):
    quote = g["context"].get("current", {})
    at = quote.get("fetched_at")
    if not at:
        return "缺盘口"
    secs = (instant(g["tip_utc"]) - instant(at)).total_seconds()
    if 0 < secs <= 3600 and g.get("run_type") == "refresh":
        return "临场刷新"
    return "提前模拟" if g.get("preview") else "赛前快照"


def line_pair(market, stat, fmt, g, m):
    prices = []
    pairs = []
    for k in ("opening", "current"):
        q = g["context"].get(k, {})
        prices.append(fmt(q.get(market)))
        p = m.get(k, {}).get(stat) if q.get(market) is not None else None
        pairs.append(pair_pct(p))
    return (" → ".join(prices), *pairs)


def report(db, day, kind, gs):
    lines = [f"# NBA {LABELS[kind]}｜美东 {day}", ""]
    if not gs:
        return "\n".join(lines + ["该比赛日暂无赛程记录。", "", FOOTER, ""])
    if kind == "review":
        lines += review(db, gs) + [""]
    valid = [g for g in gs if g.get("pure") and (kind != "review" or qualified(g))]
    sources = sorted(
        {g["context"]["current"].get("source", "未知来源") for g in valid if g["context"].get("current")}
    )
    ns = sorted({m["n"] for g in valid for m in [model(g, "pure"), model(g, "blend")] if m})
    lines += [
        "## 预测与快照",
        "",
        "时间均为北京时间。主队在前，负数表示主队让分，正数表示受让。"
        + ("盘口来源为 " + "、".join(sources) + "。" if sources else "")
        + ("每场每套模型模拟 " + "、".join(f"{n:,}" for n in ns) + " 次。" if ns else ""),
        "",
    ]
    lines += table(
        ["主队 vs 客队", "开赛", "盘口采集", "阶段", "融合比分", "融合主胜", "纯模型比分", "纯主胜"]
    )
    for g in gs:
        if g not in valid:
            lines.append(row(label(g), bj(g["tip_utc"]), "—", "无可用预测", "—", "—", "—", "—"))
            continue
        m = model(g, "blend")
        p = g["pure"]
        lines.append(
            row(
                label(g),
                bj(g["tip_utc"]),
                bj(g["context"]["current"].get("fetched_at")),
                snapshot_label(g),
                score(m),
                pct(m.get("win")),
                score(p),
                pct(p["win"]),
            )
        )
    missing = [NAMES[g["home"]] for g in valid if not g["context"].get("officials")]
    if missing:
        lines += ["", "裁判安排缺失，采用联盟均值。对应主队为" + "、".join(missing) + "。"]
    lines += [
        "",
        "初盘和快照采用同一批模拟比分分别判定。仅抓到开赛前一小时内的刷新才标临场，其余为当时可见的赛前盘口。走盘计半，缺盘或融合未收敛显示为 —。",
        "",
    ]
    for market, stat, fmt, title, sides in [
        ("spread", "cover", signed, "让分", "主穿 / 客穿"),
        ("total", "over", num, "总分", "大 / 小"),
    ]:
        lines += ["## " + title + "走势与击穿概率", ""]
        lines += table(
            [
                "主队 vs 客队",
                "初盘 → 快照",
                "融合初盘 " + sides,
                "融合快照 " + sides,
                "纯模型初盘 " + sides,
                "纯模型快照 " + sides,
            ]
        )
        for g in valid:
            a, b, c = line_pair(market, stat, fmt, g, model(g, "blend"))
            _, d, e = line_pair(market, stat, fmt, g, model(g, "pure"))
            lines.append(row(label(g), a, b, c, d, e))
        lines.append("")
    lines += [
        f"[NBA 比赛日](https://www.nba.com/games?date={day}) · [定时报告目录](README.md)",
        "",
        FOOTER,
        "",
    ]
    return "\n".join(lines)


def preview(db, day, gs, at):
    # Preview changed lines on a copy. Official runs and ledgers stay intact.
    ids = set()
    for g in gs:
        if g["status"] != "scheduled" or g["tip_utc"] <= at or g.get("locked"):
            continue
        _, latest = snapshots(db, g, at)
        old = g["context"].get("current", {})
        moved = any(latest.get(k) != old.get(k) for k in ("spread", "total"))
        if not g.get("pure") or (at < freeze_time(day) and latest and moved):
            ids.add(g["game_id"])
    if not ids:
        return gs
    with closing(sqlite3.connect(":memory:")) as scratch:
        scratch.row_factory = sqlite3.Row
        db.backup(scratch)
        with scratch:
            scratch.executemany(
                "DELETE FROM predictions WHERE game_id=? AND locked=0 AND run_type='main'",
                [(gid,) for gid in ids],
            )
        pregame(scratch, day, "main", ids)
        games = fixtures(scratch, day)
        for g in games:
            g["preview"] = g["game_id"] in ids
        return games


def freeze_time(day):
    return stamp(datetime.fromisoformat(shift(day, 1)).replace(tzinfo=BJ))


def index(out):
    lines = [
        "# NBA 定时报告",
        "",
        "按美东比赛日归档。北京时间 00:00 查看当天上午的模拟，15:00 查看同一批比赛的复盘。",
        "",
        "零点版保留零点前最近一次可用模拟。若生成延迟，会标注补发。赛前跟踪随云端任务更新，临场刷新取决于开赛前的实际采集。复盘只评估锁定的正式预测。",
        "",
    ]
    lines += table(["美东比赛日", "北京时间", "00:00 模拟", "临场变化", "15:00 复盘"])
    for day in sorted({p.name[:10] for p in out.glob("????-??-??-*.md")}, reverse=True):
        links = []
        for k, name in LABELS.items():
            path = out / f"{day}-{k}.md"
            links.append(
                f"[{name}]({path.name})" if path.is_file() else ("待更新" if k == "review" else "无存档")
            )
        lines.append(row(day, shift(day, 1), *links))
    (out / "README.md").write_text("\n".join(lines + ["", FOOTER, ""]), encoding="utf8")


def archive_grid(out, day, gs, suffix="lines"):
    """Keep the price table paired with its own pregame snapshot."""
    games = {}
    for g in gs:
        b = model(g, "blend")
        if not b.get("line_grid") or g["created_at"] >= g["tip_utc"]:
            continue
        q = g["context"]["current"]
        games[g["game_id"]] = {
            "home": g["home"],
            "away": g["away"],
            "tip_utc": g["tip_utc"],
            "source": q.get("source"),
            "captured_at": q.get("fetched_at"),
            "created_at": g["created_at"],
            "stage": snapshot_label(g),
            "n": b["n"],
            "opening": {k: g["context"]["opening"].get(k) for k in ("spread", "total")},
            "snapshot": {k: q.get(k) for k in ("spread", "total")},
            **b["line_grid"],
        }
    if games:
        data = {
            "day": day,
            "units": "percent",
            "spread": "home_cover",
            "total": "over",
            "push_credit": 0.5,
            "games": games,
        }
        (out / f"{day}-{suffix}.json").write_text(
            json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2) + "\n", encoding="utf8"
        )


def publish(db, day, root="reports/push"):
    out = Path(root)
    out.mkdir(parents=True, exist_ok=True)
    at = stamp()
    gs = fixtures(db, day)
    current = preview(db, day, gs, at)
    sim = out / f"{day}-sim.md"
    if stamp() < freeze_time(day) or not sim.exists():
        text = report(db, day, "sim", current)
        if stamp() >= freeze_time(day):
            text = text.replace("\n\n", "\n\n零点后补发，时间以各场采集记录为准。\n\n", 1)
        sim.write_text(text, encoding="utf8")
        archive_grid(out, day, current)
    (out / f"{day}-live.md").write_text(report(db, day, "live", current), encoding="utf8")
    archive_grid(out, day, current, "live-lines")
    for d in [shift(day, -1), day]:
        recorded = fixtures(db, d)
        if d != day or any(g["status"] == "final" for g in recorded):
            (out / f"{d}-review.md").write_text(report(db, d, "review", recorded), encoding="utf8")
    index(out)
