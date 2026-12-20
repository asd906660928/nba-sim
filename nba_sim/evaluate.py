import math
from collections import defaultdict

import numpy as np


def wilson(wins, n):
    if not n:
        return None, None
    z = 1.959963984540054
    p = wins / n
    center = (p + z * z / (2 * n)) / (1 + z * z / n)
    r = z * math.sqrt((p * (1 - p) + z * z / (4 * n)) / n) / (1 + z * z / n)
    return max(0.0, center - r), min(1.0, center + r)


def hit(values):
    x = list(values)
    n = len(x)
    lo, hi = wilson(sum(x), n)
    return dict(n=n, rate=float(sum(x) / n) if x else None, low=lo, high=hi, small=n < 300)


def show_hit(h):
    if not h["n"]:
        return "无样本（n=0）"
    small = "，样本太小，不能说明有优势" if h["small"] else ""
    return f"{h['rate']:.2%}（n={h['n']}，95% Wilson {h['low']:.2%}–{h['high']:.2%}{small}）"


def bootstrap(a, b, reps=5000):
    if len(a) != len(b):
        raise ValueError("paired samples required")
    if not len(a):
        return dict(n=0)
    d = np.abs(a) - np.abs(b)
    rng = np.random.default_rng(2026)
    draws = np.concatenate(
        [d[rng.integers(len(d), size=(min(256, reps - i), len(d)))].mean(1) for i in range(0, reps, 256)]
    )
    p = (1 + np.sum(np.abs(draws - d.mean()) >= abs(d.mean()))) / (reps + 1)
    return dict(
        n=len(d),
        diff=float(d.mean()),
        p=float(p),
        low=float(np.quantile(draws, 0.025)),
        high=float(np.quantile(draws, 0.975)),
    )


def sided(x, y):
    return 1.0 if x * y > 0 else (0.0 if x * y < 0 else 0.5)


def market_stats(samples):
    group = defaultdict(list)

    def add(k, x, y):
        if x:
            group[k].append(sided(x, y))

    for s in samples:
        for k, market, sign, title in [("margin", "spread", -1, "让分"), ("total", "total", 1, "总分")]:
            actual = s["hp"] + sign * s["ap"]
            model = s["model"][k]
            op = s.get("opening", {}).get(market)
            cl = s.get("close", {}).get(market)
            now = s.get("current", {}).get(market)
            if now is not None:
                add(title + " · 预测时点", model - sign * now, actual - sign * now)
            if op is None:
                continue
            a = sign * op
            add(title + " · 初盘", model - a, actual - a)
            if cl is None:
                continue
            b = sign * cl
            move = b - a
            add(title + " · CLV 方向", model - a, move)
            for threshold in (1, 2):
                if abs(move) < threshold:
                    continue
                prefix = f"{title}移动 ≥{threshold} · "
                add(prefix + "相对初盘", move, actual - a)
                add(prefix + "相对收盘", move, actual - b)
                add(prefix + ("同向" if (model - a) * move > 0 else "反向"), model - a, actual - a)
    return {k: hit(v) for k, v in sorted(group.items())}


def evaluate(samples, reps=5000):
    n = len(samples)
    if not n:
        return dict(n=0)
    p = np.array([s["model"]["win"] for s in samples])
    y = np.array([s["hp"] > s["ap"] for s in samples], float)
    bins = []
    for i in range(10):
        mask = np.minimum((10 * p).astype(int), 9) == i
        bins.append(
            dict(bin=i, mean=float(p[mask].mean()) if mask.any() else None, observed=hit(y[mask]))
        )
    errors = {}
    for key, market, sign in [("margin", "spread", -1), ("total", "total", 1)]:
        actual = np.array([s["hp"] + sign * s["ap"] for s in samples])
        model = np.array([s["model"][key] for s in samples])
        values = {}
        for source in ("model", "opening", "close"):
            pred = (
                model
                if source == "model"
                else sign * np.array([s.get(source, {}).get(market) for s in samples], float)
            )
            ok = np.isfinite(pred)
            diff = pred[ok] - actual[ok]
            if len(diff):
                values[source] = dict(
                    n=len(diff), mae=float(np.mean(abs(diff))), rmse=float(np.sqrt(np.mean(diff**2)))
                )
                if source == "close":
                    values["paired"] = bootstrap(model[ok] - actual[ok], diff, reps)
        errors[key] = values
    minutes = [e for s in samples for e in s.get("minute_errors", [])]
    margins = [s["hp"] - s["ap"] for s in samples]
    return dict(
        n=n,
        accuracy=hit([sided(a - 0.5, b - 0.5) for a, b in zip(p, y)]),
        brier=float(np.mean((p - y) ** 2)),
        logloss=float(-np.mean(np.log(np.clip(np.where(y, p, 1 - p), 1e-12, 1)))),
        bins=bins,
        errors=errors,
        markets=market_stats(samples),
        minutes=dict(n=len(minutes), mae=float(np.mean(minutes)) if minutes else None),
        actual_sd=float(np.std(margins)),
        sim_sd=float(np.mean([s["model"]["margin_sd"] for s in samples])),
        actual_corr=float(np.corrcoef([[s["hp"] for s in samples], [s["ap"] for s in samples]])[0, 1])
        if n > 1 and all(np.std([s[k] for s in samples]) > 0 for k in ("hp", "ap"))
        else None,
        sim_corr=float(np.mean([s["model"].get("corr") or 0 for s in samples])),
    )


def text_report(m):
    if not m["n"]:
        return "暂无已锁定的样本外比赛（n=0）。"
    n = m["n"]
    lines = [
        f"胜负命中率 {show_hit(m['accuracy'])}。",
        f"Brier {m['brier']:.4f}，对数损失 {m['logloss']:.4f}（各 n={n}）。",
        f"逐场模拟分差标准差均值 {m['sim_sd']:.2f}，实际跨场标准差 {m['actual_sd']:.2f}（各 n={n}，两者口径不同）。",
    ]
    if m["minutes"]["n"]:
        lines.append(f"上场时间 MAE {m['minutes']['mae']:.2f} 分钟（n={m['minutes']['n']} 人场）。")
    lines.append("|指标|来源|样本数|MAE|RMSE|\n|---|---|---:|---:|---:|")
    tests = []
    for k, title in (("margin", "分差"), ("total", "总分")):
        for key, source in (("model", "模型"), ("opening", "初盘"), ("close", "收盘")):
            r = m["errors"][k].get(key)
            if r:
                lines[-1] += f"\n|{title}|{source}|{r['n']}|{r['mae']:.2f}|{r['rmse']:.2f}|"
        test = m["errors"][k].get("paired")
        if test:
            tests.append(
                f"{title} MAE 配对差（模型减收盘）{test['diff']:+.2f}，95% 区间 [{test['low']:.2f}, {test['high']:.2f}]，双侧 p={test['p']:.4f}（n={test['n']}）。"
            )
    lines += tests + ["### 可靠性分组"]
    for b in m["bins"]:
        lines.append(
            f"- {b['bin'] * 10}–{(b['bin'] + 1) * 10}%　"
            + (
                f"预测均值 {b['mean']:.2%}，实际 {show_hit(b['observed'])}"
                if b["mean"] is not None
                else "n=0"
            )
        )
    lines.append(
        "### 盘口方向统计\n\n美式赔率 -110 的打平线为 52.38%。走盘计半，模型与盘口相等时不计方向。"
    )
    lines.extend("- " + k + "　" + show_hit(v) for k, v in m["markets"].items())
    return "\n\n".join(lines)
