from collections import defaultdict

import numpy as np
from sklearn.feature_extraction import DictVectorizer
from sklearn.linear_model import Ridge


def fit_rapm(h, as_of):
    # Each stint contributes one row per direction, weighted by possessions.
    x, y, weights = [], [], []
    for s in h.stints:
        if s["stop"] <= s["start"] or min(s["hp"], s["ap"]) < 0:
            continue
        home = s["home5"].split(",")
        away = s["away5"].split(",")
        if len(set(home + away)) != 10:
            continue
        for a, b, pts, poss in [(home, away, s["hp"], s["hposs"]), (away, home, s["ap"], s["aposs"])]:
            if poss < 1:
                continue
            x.append({**{"o" + p: 1.0 for p in a}, **{"d" + p: -1.0 for p in b}})
            y.append(pts / poss)
            weights.append(poss)
    if not x:
        return {}
    v = DictVectorizer()
    matrix = v.fit_transform(x)
    exposure = np.asarray(matrix.power(2).T @ np.array(weights))
    # The prior effective sample size scales with data per player.
    penalty = max(1.0, float(np.median(exposure)) * np.log1p(matrix.shape[1]))
    ridge = Ridge(alpha=penalty, solver="lsqr", tol=1.0e-5)
    ridge.fit(matrix, y, sample_weight=weights)
    result = defaultdict(lambda: dict(off=0.0, defense=0.0))
    for key, i in v.vocabulary_.items():
        result[key[1:]]["off" if key[0] == "o" else "defense"] = float(ridge.coef_[i])
    return dict(result)
