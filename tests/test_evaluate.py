import pytest

from nba_sim.evaluate import bootstrap, hit, market_stats, show_hit, wilson


def test_wilson():
    assert wilson(0, 0) == (None, None)
    assert wilson(5, 10) == pytest.approx((0.23659309, 0.76340691))
    assert "样本太小" in show_hit(hit([1] * 299))
    assert "样本太小" not in show_hit(hit([1] * 300))


def test_bootstrap():
    assert bootstrap([1, -2], [1, 2])["p"] == 1
    a = bootstrap([3, -4], [1, 2])
    assert a["p"] < 0.001 and a["diff"] == 2 and a["low"] == a["high"] == 2
    assert bootstrap([1, 2, 3], [3, 2, 1])["p"] == 1
    with pytest.raises(ValueError):
        bootstrap([1], [])


def test_movement_directions():
    r = dict(
        model={"margin": 4, "total": 211},
        opening={"spread": -1, "total": 214},
        close={"spread": -3, "total": 212},
        hp=107,
        ap=104,
    )
    stats = market_stats([r])
    assert stats["让分移动 ≥2 · 相对收盘"]["rate"] == 0.5
    assert stats["总分移动 ≥1 · 同向"]["rate"] == 1.0
