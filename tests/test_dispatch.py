from nba_sim import dispatch as d
from nba_sim.db import connect


def test_local_dates_and_missing_lines():
    assert d.freeze_time("2026-12-31") == "2026-12-31T16:00:00+00:00"
    assert d.freeze_time("2026-07-01") == "2026-07-01T16:00:00+00:00"
    g = {"context": {"opening": {"spread": 1.5}, "current": {"spread": -1.5}}}
    m = {"opening": {"cover": 0.61}, "current": {"cover": 0.46}}
    assert d.line_pair("spread", "cover", d.signed, g, m) == (
        "+1.5 → -1.5",
        "61.0% / 39.0%",
        "46.0% / 54.0%",
    )
    assert d.line_pair("total", "over", d.num, g, m) == ("— → —", "—", "—")


def test_only_actual_late_snapshot_and_locked_results():
    g = {
        "home": "SAS",
        "away": "MIL",
        "hp": 118,
        "ap": 103,
        "status": "final",
        "locked": 1,
        "tip_utc": "2026-12-22T01:00:00+00:00",
        "created_at": "2026-12-22T00:20:01+00:00",
        "run_type": "refresh",
        "context": {
            "current": {"spread": -11.5, "total": 223.5, "fetched_at": "2026-12-22T00:20:00+00:00"}
        },
        "blend": {"converged": True, "current": {"cover": 0.59, "over": 0.54}},
    }
    assert d.snapshot_label(g) == "临场刷新"
    assert d.settlement(g, g["context"]["current"]) == "马刺 / 小"
    assert d.settlement(g, {"spread": -15.5, "total": 221}) == "雄鹿 / 走"
    assert d.metric([g], "blend", 1).startswith("1/1")
    assert d.metric([g], "blend", 2).startswith("0/1")
    g["context"]["current"]["fetched_at"] = "2026-12-21T21:00:00+00:00"
    assert d.snapshot_label(g) == "赛前快照"
    g["locked"] = 0
    assert d.metric([g], "blend", 1) == "无样本"
    g["locked"] = 1
    g["created_at"] = g["tip_utc"]
    assert d.metric([g], "blend", 1) == "无样本"


def test_midnight_edition_frozen_after_cutoff(tmp_path, monkeypatch):
    db = connect(tmp_path / "sample.db")
    out = tmp_path / "push"
    day = "2026-12-22"
    monkeypatch.setattr(
        d,
        "stamp",
        lambda value=None: (
            "2026-12-22T16:01:00+00:00"
            if value is None
            else value.astimezone(d.instant("2026-12-22T00:00Z").tzinfo).isoformat()
        ),
    )
    d.publish(db, day, out)
    report = out / f"{day}-sim.md"
    assert "零点后补发" in report.read_text("utf8")
    report.write_text("frozen", encoding="utf8")
    d.publish(db, day, out)
    assert report.read_text("utf8") == "frozen"
    assert "2026-12-21-review.md" in (out / "README.md").read_text("utf8")
