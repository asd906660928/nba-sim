import numpy as np
from sklearn.feature_extraction import DictVectorizer
from sklearn.linear_model import Ridge

KEYS = ("pf", "fta", "pace", "bias")


def officials(h, as_of):
    x, y = [], []
    for gid, refs in h.refs.items():
        g = h.games[gid]
        a, b = [g["stats"][g[k]] for k in ("home", "away")]
        x.append({"H" + g["home"]: 1, "A" + g["away"]: 1, **{"R" + r: 1 for r in refs if r}})
        y.append(
            [a["pf"] + b["pf"], a["fta"] + b["fta"], (a["poss"] + b["poss"]) / 2, a["fta"] - b["fta"]]
        )
    if not x:
        return {}
    v = DictVectorizer()
    design = v.fit_transform(x)
    model = Ridge(alpha=max(1.0, np.sqrt(len(x))), solver="lsqr").fit(design, y)
    scale = np.maximum(np.mean(y, axis=0), 1)
    scale[3] = scale[1]
    return {
        key[1:]: dict(zip(KEYS, np.exp(model.coef_[:, i] / scale)))
        for key, i in v.vocabulary_.items()
        if key.startswith("R")
    }


def crew(refs, assignment, as_of):
    return {
        k: float(np.mean([refs.get(name, {}).get(k, 1.0) for name in assignment])) if assignment else 1.0
        for k in KEYS
    }
