from nba_sim.report import market_brief, market_result, pair_pct, signed


def test_market_brief_keeps_forecast_and_opening_separate():
    game = {
        "home": "BKN",
        "away": "WAS",
        "status": "final",
        "locked": 1,
        "hp": 105,
        "ap": 102,
        "run_type": "refresh",
        "context": {
            "opening": {"spread": -3.5, "total": 224.5},
            "current": {
                "spread": -2.5,
                "total": 224.5,
                "source": "DraftKings",
                "fetched_at": "2026-12-20T17:04:09+00:00",
            },
        },
        "pure": {
            "opening": {"cover": 0.572, "over": 0.6772},
            "current": {"cover": 0.601, "over": 0.6772},
        },
        "blend": {
            "converged": True,
            "opening": {"cover": 0.534, "over": 0.5542},
            "current": {"cover": 0.5648, "over": 0.5542},
        },
    }
    text = "\n".join(market_brief([game]))
    current, opening = text.split("<details>")
    assert "DraftKings 12/20 12:04 ET（临场刷新）" in current
    assert "|BKN vs WAS|-2.5|56.5% / 43.5%|60.1% / 39.9%|224.5|55.4% / 44.6%|" in current
    assert "105–102 · BKN / 小" in current
    assert "|-3.5|53.4% / 46.6%|" in opening
    assert "105–102 · WAS / 小" in opening
    game["blend"]["converged"] = False
    game["context"]["current"] = {"spread": 2.5}
    text = "\n".join(market_brief([game]))
    assert "|+2.5|—|60.1% / 39.9%|—|—|—|105–102 · BKN / —|" in text
    assert "56.5%" not in text
    assert not market_brief([{"pure": None}])


def test_market_result_only_for_locked_final_and_pushes():
    g = {"home": "A", "away": "B", "status": "live", "locked": True, "hp": 99, "ap": 103}
    quote = {"spread": 4, "total": 202}
    assert market_result(g, quote) == "—"
    g["status"] = "final"
    assert market_result(g, quote) == "99–103 · 走 / 走"
    assert market_result(g, {"spread": 4.5, "total": 201.5}) == "99–103 · A / 大"
    g["locked"] = False
    assert market_result(g, quote) == "—"
    assert pair_pct(0) == "0.0% / 100.0%"
    assert pair_pct(0.5) == "50.0% / 50.0%"
    assert pair_pct(None) == signed(None) == "—"
    assert signed(0) == "0.0"
