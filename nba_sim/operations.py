"""Check real scheduled runs, excluding local and manual executions."""

import json
import os
from pathlib import Path
import subprocess

from .config import FOOTER, et_day, shift
from .db import games, one, rows


def execution():
    return dict(event=os.getenv("GITHUB_EVENT_NAME", "local"), run_id=os.getenv("GITHUB_RUN_ID"))


def audit(db, day, runs):
    good = {
        str(r["databaseId"]) for r in runs if r["event"] == "schedule" and r["conclusion"] == "success"
    }
    history = []
    for i in (3, 2, 1):
        d = shift(day, -i)
        failed = sum(
            r["event"] == "schedule"
            and et_day(r["createdAt"]) == d
            and r["conclusion"] not in ("success", "", None)
            for r in runs
        )
        scheduled = {g["game_id"] for g in games(db, d) if g["status"] != "deferred"}
        completed = {"main": set(), "refresh": set()}
        post = False
        for row in rows(db, "SELECT * FROM tasks WHERE day=?", d):
            v = json.loads(row["detail"])
            if v.get("event") != "schedule" or str(v.get("run_id")) not in good:
                continue
            if row["kind"] == "postgame":
                post = bool(v.get("calibrated")) and bool(
                    one(db, "select day from calibration_runs where day=?", d)
                )
            elif row["kind"] in completed and v.get("completed") == len(v["ids"]):
                for gid in v["ids"]:
                    if one(
                        db,
                        "select 1 from predictions where game_id=? and run_type=? and locked=1",
                        gid,
                        row["kind"],
                    ):
                        completed[row["kind"]].add(gid)
        passed = (
            bool(scheduled)
            and not failed
            and post
            and all(scheduled <= done for done in completed.values())
        )
        history.append(
            dict(
                day=d,
                events=len(scheduled),
                main=len(completed["main"]),
                refresh=len(completed["refresh"]),
                post=post,
                failed=failed,
                passed=passed,
            )
        )
    return history


def publish(db, day, reports):
    if os.getenv("GITHUB_ACTIONS") != "true":
        return
    try:
        data = subprocess.check_output(
            [
                "gh",
                "run",
                "list",
                "--workflow",
                "daily.yml",
                "--event",
                "schedule",
                "--limit",
                "180",
                "--json",
                "databaseId,createdAt,event,conclusion",
            ],
            timeout=25,
            text=True,
        )
        history = audit(db, day, json.loads(data))
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        print("Scheduled run history unavailable", type(exc).__name__)
        return
    result = "通过" if all(r["passed"] for r in history) else "尚未满足"
    lines = [
        "# 云端连续运行核验",
        "",
        f"截至美东 {day}，最近三个完整自然日的结论为**{result}**。",
        "",
        "仅计 GitHub 已成功完成的定时任务。主预测与临场刷新要覆盖当日全部非延期比赛，且锁定入库。赛后要有真实校准记录。手动运行、无比赛日和仍在执行的任务不计入通过。",
        "",
        "|美东日期|场次|主预测|临场刷新|赛后校准|失败任务|核验|",
        "|---|---:|---:|---:|---|---:|---|",
    ]
    for r in history:
        lines.append(
            f"|{r['day']}|{r['events']}|{r['main']}|{r['refresh']}|{'是' if r['post'] else '待核验'}|{r['failed']}|{'通过' if r['passed'] else '待核验'}|"
        )
    lines.extend(["", FOOTER, ""])
    Path(reports).mkdir(exist_ok=True)
    (Path(reports) / "operations.md").write_text("\n".join(lines), encoding="utf8")
