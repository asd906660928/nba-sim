import json
from datetime import datetime
from pathlib import Path

import markdown
from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape

from ..backtest import minute_errors
from ..config import ET, FOOTER, et_day, instant, shift, stamp
from ..db import games, one, rows
from ..evaluate import evaluate, show_hit
from ..features import build
from ..ledger import entries, groups, settle, totals
from ..parameters import current
from ..pipeline import locked_samples

NAV = {
    "index": "比赛预测",
    "calibration": "校准与回测",
    "ledger": "账本",
    "players": "球员能力值",
    "teams": "球队与教练",
    "referees": "裁判",
    "method": "方法说明",
}
ROOT = Path(__file__).resolve().parent


def num(x, d=1):
    return "—" if x is None else f"{x:.{d}f}"


def pct(x):
    return "—" if x is None else f"{x:.1%}"


def signed(x):
    return "—" if x is None else f"{x:+.1f}" if x else "0.0"


def pair_pct(p):
    if p is None:
        return "—"
    # Both sides share pushes equally. Round once so the pair always totals 100%.
    tenths = round(1000 * p)
    return f"{tenths / 10:.1f}% / {(1000 - tenths) / 10:.1f}%"


def market_result(g, quote):
    if g["status"] != "final" or not g["locked"] or g["hp"] is None or g["ap"] is None:
        return "—"

    def side(value, above, below):
        return above if value > 0 else below if value < 0 else "走"

    spread, total = quote.get("spread"), quote.get("total")
    margin = g["hp"] - g["ap"]
    cover = side(margin + spread, g["home"], g["away"]) if spread is not None else "—"
    ou = side(g["hp"] + g["ap"] - total, "大", "小") if total is not None else "—"
    return f"{g['hp']}–{g['ap']} · {cover} / {ou}"


def market_brief(fixtures):
    predicted = [g for g in fixtures if g["pure"]]
    if not predicted:
        return []
    lines = [
        "## 盘口击穿概率（赛前）",
        (
            "主队在前。负数表示主队让分，正数表示受让。主队净胜分加盘口大于零为主队赢盘，"
            "两队总分超过总分线为大分。模拟走盘时双方各计一半。缺盘或融合未收敛的对应项显示为 —。"
        ),
        "### 预测时盘口",
    ]
    sources = {}
    for g in predicted:
        quote = g["context"]["current"]
        if quote.get("fetched_at"):
            time = instant(quote["fetched_at"]).astimezone(ET).strftime("%m/%d %H:%M")
            label = "临场刷新" if g["run_type"] == "refresh" else "主预测"
            n = g["pure"].get("n")
            simulations = f"　每场模拟 {n:,} 次" if n else ""
            key = f"{quote['source']} {time} ET（{label}）{simulations}"
            sources.setdefault(key, []).append(g["home"])
    if sources:
        lines.append(
            "盘口快照按主队分组。\n\n"
            + "\n".join(f"- {label}　{'、'.join(teams)}" for label, teams in sources.items())
        )
    for key in ("current", "opening"):
        if key == "opening":
            lines.append("<details><summary>初盘对照（同一批赛前模拟）</summary>")
        table = [
            "|主队 vs 客队|主队盘口|融合 主穿 / 客穿|纯模型 主穿 / 客穿|总分线|融合 大 / 小|纯模型 大 / 小|终场 · 赢盘方 / 大小|",
            "|---|---:|---:|---:|---:|---:|---:|---|",
        ]
        for g in predicted:
            quote = g["context"][key]
            pure = g["pure"][key]
            blend = g["blend"]
            fused = blend[key] if blend and blend["converged"] else {}
            cells = [f"{g['home']} vs {g['away']}"]
            for market, stat, fmt in (("spread", "cover", signed), ("total", "over", num)):
                line = quote.get(market)
                cells.append(fmt(line))
                for model in (fused, pure):
                    cells.append(pair_pct(model.get(stat)) if line is not None else "—")
            cells.append(market_result(g, quote))
            table.append("|" + "|".join(cells) + "|")
        lines.append("\n".join(table))
    lines.append("</details>")
    return lines


def fixtures(db, day):
    result = []
    for g in games(db, day):
        p = one(
            db,
            "select * from predictions where game_id=? and created_at<? order by created_at desc,id desc limit 1",
            g["game_id"],
            g["tip_utc"],
        )
        g["time"] = instant(g["tip_utc"]).astimezone(ET).strftime("%H:%M")
        g.update(pure=None, blend=None, context={}, run_type=None)
        if p:
            g.update(p)
            for key in ("context", "pure", "blend"):
                g[key] = json.loads(p[key]) if p[key] else None
        result.append(g)
    return result


def daily(c):
    lines = [
        f"# NBA 比赛日报 · {c['day']}（美东）",
        "## 昨日赛果与锁定预测",
        "|客队 @ 主队|实际主–客|预测主–客|\n|---|---:|---:|",
    ]
    for g in c["yesterday"]:
        m = g["pure"]
        actual = f"{g['hp']}–{g['ap']}" if g["status"] == "final" else "未完赛"
        pred = f"{m['home']:.1f}–{m['away']:.1f}" if m and g["locked"] else "无锁定预测"
        lines[-1] += f"\n|{g['away']} @ {g['home']}|{actual}|{pred}|"
    if not c["yesterday"]:
        lines.append("昨日无赛事记录。")
    lines += [
        "## 今日预测与走势",
        "下表比分均为主队在前。让分为主队视角，负数代表主队让分。",
        "|时间 ET|客队 @ 主队|纯模型|纯主胜率|融合|融合主胜率|主队盘口 初→预测时|总分 初→预测时|去水主胜率 初→预测时|\n|---|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    notes = []
    for g in c["fixtures"]:
        m = g["pure"]
        b = g["blend"]
        game = f"{g['away']} @ {g['home']}"
        if not m:
            notes.append(game + " 尚无赛前预测")
            continue
        ctx = g["context"]

        def pair(k, fn=num, mv=ctx["movement"]):
            return fn(mv[k]["open"]) + " → " + fn(mv[k]["current"])

        score = f"{b['home']:.1f}–{b['away']:.1f}" if b and b["converged"] else "—"
        blend_win = pct(b["win"]) if b and b["converged"] else "—"
        lines[-1] += (
            f"\n|{g['time']}|{game}|{m['home']:.1f}–{m['away']:.1f}|{pct(m['win'])}|{score}|{blend_win}|"
            f"{pair('spread', signed)}|{pair('total')}|{pair('win', pct)}|"
        )
        if not ctx["officials"]:
            notes.append(game + " 缺裁判安排，采用联盟均值")
        if not ctx["current"]:
            notes.append(game + " 缺赛前盘口")
        if b and not b["converged"]:
            notes.append(game + " 融合未收敛")
    lines += market_brief(c["fixtures"])
    lines += ["## 账本与校准"]
    for k, v in c["groups"].items():
        lines.append(f"- {k}　模拟净额 {v['net']:+.2f} 美元，{show_hit(v['hit'])}")
    lines.append(
        f"融合权重为分差 {c['params']['w_margin']:.3f}、总分 {c['params']['w_total']:.3f}。-110 赔率下打平线为 52.38%。"
    )
    if c["runs"]:
        last = c["runs"][0]
        lines.append(
            f"最近校准 {last['day']}（n={last['n']}）　"
            + "，".join(f"{k} {v['before']:.3f} → {v['after']:.3f}" for k, v in last["changes"].items())
        )
    else:
        lines.append("尚无已锁定并完赛的线上校准批次。")
    lines += c["params"]["alerts"] + ["## 数据完整性"]
    lines += notes + [r["source"] + " 抓取失败，详见同步日志。" for r in c["errors"]]
    if not notes and not c["errors"]:
        lines.append("未记录主要接口错误。")
    lines.append(FOOTER)
    return "\n\n".join(lines) + "\n"


def render(db, day, private=False, destination=None, reports="reports", as_of=None):
    at = stamp(as_of)
    cutoff = (
        at if day >= et_day(at) else stamp(datetime.fromisoformat(day + "T23:59:59").replace(tzinfo=ET))
    )
    f = build(db, cutoff)
    rep = Path(reports)
    rep.mkdir(parents=True, exist_ok=True)
    site = Path(destination or ("private/site" if private else "site"))
    if private and "private" not in site.parts:
        raise ValueError("个人看板只能输出到 private 目录")
    site.mkdir(parents=True, exist_ok=True)
    hist = rep / "backtest.json"
    bt = json.loads(hist.read_text("utf8")) if hist.exists() else {}
    with db:
        settle(db)
    samples = locked_samples(db, day, at)
    for row in samples:
        row["minute_errors"] = minute_errors(db, row["game_id"], row["model"])
    live = evaluate(samples)
    types = {k: evaluate(locked_samples(db, day, at, k)) for k in ("main", "refresh")}
    daily_runs = rows(db, "SELECT * FROM calibration_runs WHERE day<=? ORDER BY day DESC", day)
    for rec in daily_runs:
        for k in ("metrics", "changes"):
            rec[k] = json.loads(rec[k])
    paper = entries(db)
    user = entries(db, True) if private else []
    method = ROOT.parents[1] / "METHOD.md"
    method_html = (
        markdown.markdown(method.read_text("utf8"), extensions=["tables", "fenced_code"])
        if method.exists()
        else ""
    )
    env = Environment(
        loader=FileSystemLoader(ROOT / "templates"),
        autoescape=select_autoescape(["html"]),
        undefined=StrictUndefined,
    )
    env.filters.update(num=num, pct=pct, hit=show_hit, signed=signed, pair_pct=pair_pct)
    c = {
        "day": day,
        "nav": NAV,
        "fixtures": fixtures(db, day),
        "yesterday": fixtures(db, shift(day, -1)),
        "features": f,
        "players": sorted(
            [p for team in f["players"].values() for p in team], key=lambda p: -p["rating"]
        ),
        "runs": daily_runs,
        "params": current(db, at),
        "metrics": live,
        "types": types,
        "backtest": bt,
        "private": private,
        "paper": paper,
        "groups": groups(paper),
        "user": user,
        "personal": totals(user),
        "footer": FOOTER,
        "method": method_html,
        "generated": instant(at).astimezone(ET).strftime("%m/%d %H:%M"),
        "errors": rows(
            db,
            "select distinct source from sync_log where julianday(fetched_at)>=julianday(?)-1 order by source limit 8",
            at,
        ),
    }
    note = daily(c)
    (rep / (day + ".md")).write_text(note, encoding="utf8")
    (site / "daily.md").write_text(note, encoding="utf8")
    if (rep / "backtest.md").exists():
        (site / "backtest.md").write_bytes((rep / "backtest.md").read_bytes())
    for name in ("ui.css", "ui.js"):
        (site / name).write_bytes((ROOT / "templates" / name).read_bytes())
    for page in NAV:
        content = env.get_template("base.html").render(page=page, **c)
        (site / (page + ".html")).write_text(content, encoding="utf8")
    return site
