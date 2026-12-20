import hashlib
import json
import os
import subprocess

from .config import dump, stamp
from .db import one, put

# Prior, lower bound, upper bound. All other fitted quantities are statistics.
REGISTRY = {
    "half_life": (10, 5, 25),
    "window": (120, 30, 300),
    "damping": (0.3, 0.01, 0.3),
    "temperature": (1.0, 0.5, 3.0),
    "w_margin": (0.35, 0.05, 0.8),
    "w_total": (0.35, 0.05, 0.8),
    "prior_n": (60, 20, 200),
    "residual_decay": (0.15, 0.01, 0.3),
    "temperature_window": (200, 50, 500),
    "pace_share": (0.25, 0.0, 1.0),
}


def initial():
    return {k: v[0] for k, v in REGISTRY.items()} | dict(offsets={}, residuals={}, bounds={}, alerts=[])


def revision():
    try:
        return subprocess.check_output(
            [
                "git",
                "log",
                "-1",
                "--format=%H",
                "--",
                "nba_sim/engine",
                "nba_sim/features",
                "nba_sim/parameters.py",
                "nba_sim/pipeline.py",
                "nba_sim/calibrate.py",
                "nba_sim/market.py",
                "requirements.txt",
            ],
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip() or os.getenv("GITHUB_SHA", "unversioned")
    except (OSError, subprocess.CalledProcessError):
        return os.getenv("GITHUB_SHA", "unversioned")


def register(db, params, at, reason, tag=""):
    rev = revision()
    data = dump(params)
    version = hashlib.sha256((rev + data + tag).encode()).hexdigest()[:16]
    put(
        db,
        "model_versions",
        at,
        version=version,
        params=data,
        git_commit=rev,
        created_at=at,
        reason=reason,
    )
    return version


def current(db, as_of):
    r = one(
        db,
        """SELECT v.* FROM model_versions v JOIN calibration_runs c ON v.version=c.version
       WHERE v.created_at<=? ORDER BY c.day DESC LIMIT 1""",
        stamp(as_of),
    )
    if not r:
        seed = one(
            db,
            "SELECT params FROM model_versions WHERE reason='赛季前推初始化' AND created_at<=? ORDER BY created_at DESC LIMIT 1",
            stamp(as_of),
        )
        return json.loads(seed["params"]) if seed else initial()
    return json.loads(r["params"])
