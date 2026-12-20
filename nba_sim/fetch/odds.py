from ..db import put


def number(x):
    try:
        return float(
            str(x).lower().lstrip("ou ").replace("−", "-").replace("even", "100").replace("pk", "0")
        )
    except (TypeError, ValueError):
        return None


def parse(items, final):
    for item in items or []:
        if "draftkings" not in item.get("provider", {}).get("name", "").lower().replace(" ", ""):
            continue
        for stage in ("open", "close"):

            def field(m, s, f="odds"):
                return number(item.get(m, {}).get(s, {}).get(stage, {}).get(f))

            v = dict(
                spread=field("pointSpread", "home", "line"),
                total=field("total", "over", "line"),
                home_ml=field("moneyline", "home"),
                away_ml=field("moneyline", "away"),
                home_odds=field("pointSpread", "home"),
                away_odds=field("pointSpread", "away"),
                over_odds=field("total", "over"),
                under_odds=field("total", "under"),
            )
            if v["spread"] is None:
                away = field("pointSpread", "away", "line")
                if away is not None:
                    v["spread"] = -away
            if stage == "close":
                h = item.get("homeTeamOdds", {})
                a = item.get("awayTeamOdds", {})
                fallback = dict(
                    total=item.get("overUnder"),
                    spread=item.get("spread"),
                    home_ml=h.get("moneyLine"),
                    away_ml=a.get("moneyLine"),
                    home_odds=h.get("spreadOdds"),
                    away_odds=a.get("spreadOdds"),
                    over_odds=item.get("overOdds"),
                    under_odds=item.get("underOdds"),
                )
                if fallback["spread"] is not None and "favorite" in h:
                    fallback["spread"] = abs(float(fallback["spread"])) * (-1 if h["favorite"] else 1)
                for k in v:
                    if v[k] is None:
                        v[k] = number(fallback[k])
            if any(x is not None for x in v.values()):
                yield dict(v, source="DraftKings", kind=stage if final or stage == "open" else "current")
        break


def save(db, gid, doc, at, final=False):
    for row in parse(doc.get("pickcenter" if final else "odds"), final):
        put(db, "line_snapshots", at, game_id=gid, **row)
