import os,subprocess,hashlib
import json
from .db import one,put
from .config import stamp,dump
# Prior, lower bound, upper bound. All other fitted quantities are statistics.
REGISTRY={
    "half_life":(10,5,25),"window":(120,30,300),"damping":(.3,.01,.3),
    "temperature":(1.,.5,3.),"w_margin":(.35,.05,.8),"w_total":(.35,.05,.8),
    "prior_n":(60,20,200),"residual_decay":(.15,.01,.3),"temperature_window":(200,50,500),
    "pace_share":(.25,0.,1.)}
def initial():
    return {k:v[0] for k,v in REGISTRY.items()}|dict(offsets={},residuals={},bounds={},alerts=[])
def revision():
    try:return subprocess.check_output(["git","rev-parse","HEAD"],text=True,stderr=subprocess.DEVNULL).strip()
    except (OSError,subprocess.CalledProcessError):return os.getenv("GITHUB_SHA","unversioned")
def register(db,params,at,reason,tag=""):
    rev=revision()
    data=dump(params)
    version=hashlib.sha256((rev+data+tag).encode()).hexdigest()[:16]
    put(db,"model_versions",at,version=version,params=data,git_commit=rev,created_at=at,reason=reason)
    return version
def current(db,as_of):
    r=one(db,"""SELECT v.* FROM model_versions v JOIN calibration_runs c ON v.version=c.version
       WHERE v.created_at<=? ORDER BY c.day DESC LIMIT 1""",stamp(as_of))
    if not r:
        seed=one(db,"SELECT params FROM model_versions WHERE reason='赛季前推初始化' AND created_at<=? ORDER BY created_at DESC LIMIT 1",stamp(as_of))
        return json.loads(seed["params"]) if seed else initial()
    return json.loads(r["params"])
