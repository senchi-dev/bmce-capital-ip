"""v6: ordered logit cut / hold / hike. Follows model/SPEC_v6.md; do not edit the design here.

Run:  python3 model/ologit_v6.py        (writes model/results_v6.json)
"""
import json
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import minimize

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import bam_series  # noqa: E402

SAMPLE_START, TEST_START = "2008-01-01", "2013-01-01"
REF, LAG, PRIOR_SD, N_PERM = 2.0, 2, 2.0, 10_000
V1_BRIER = 0.1523


def data():
    cpi = pd.read_csv(ROOT / "model" / "imf_cpi_mar.csv", index_col=0)["cpi"]
    cpi.index = pd.PeriodIndex(cpi.index, freq="M")
    infl = (cpi / cpi.shift(12) - 1) * 100
    dec = bam_series.decisions()
    rows, last_dir = [], 0
    for k in range(1, len(dec)):
        d, v = dec[k]
        s = int(np.sign(round((v - dec[k - 1][1]) * 100)))
        if d >= SAMPLE_START:
            m = pd.Period(d[:7], "M") - LAG
            rows.append({"date": d, "y": s + 1, "infl": float(infl[m]), "x": float(infl[m]) - REF, "last_dir": last_dir})
        if s != 0:
            last_dir = s
    return pd.DataFrame(rows)


def L(z):
    return 1 / (1 + np.exp(-z))


def probs(theta, X):
    k1, k2 = theta[0], theta[0] + np.exp(theta[1])
    eta = X @ theta[2:]
    c1, c2 = L(k1 - eta), L(k2 - eta)
    return np.column_stack([c1, c2 - c1, 1 - c2])


def fit(X, y):
    def nll(th):
        p = np.clip(probs(th, X)[np.arange(len(y)), y], 1e-12, None)
        return -np.log(p).sum() + np.sum(th[2:] ** 2) / (2 * PRIOR_SD ** 2)
    th0 = np.r_[-2.0, np.log(4.0), np.zeros(X.shape[1])]
    return minimize(nll, th0, method="BFGS").x


def mbrier(P, y):
    Y = np.eye(3)[y]
    return float(np.mean(np.sum((P - Y) ** 2, 1)))


def run(D, cols):
    X, y = D[cols].values.astype(float), D.y.values
    test = np.where(D.date >= TEST_START)[0]
    P, base, rep = [], [], []
    for t in test:
        P.append(probs(fit(X[:t], y[:t]), X[t:t + 1])[0])
        base.append(np.bincount(y[:t], minlength=3) / t)
        rep.append(np.eye(3)[y[t - 1]])
    P, yt = np.array(P), y[test]
    sc = {"model": mbrier(P, yt), "hold": mbrier(np.tile([0, 1, 0], (len(yt), 1)), yt),
          "repeat": mbrier(np.array(rep), yt), "base_rates": mbrier(np.array(base), yt)}
    pm, mv = P[:, 0] + P[:, 2], (yt != 1).astype(float)
    rng = np.random.default_rng(42)
    perm = np.array([mbrier(P, rng.permutation(yt)) for _ in range(N_PERM)])
    moves = yt != 1
    model_dir = np.where(P[:, 2] > P[:, 0], 2, 0)
    out = {"multi_brier": {k: round(v, 4) for k, v in sc.items()},
           "move_brier": round(float(np.mean((pm - mv) ** 2)), 4), "v1_move_brier": V1_BRIER,
           "permutation_p": round(float((np.sum(perm <= sc["model"]) + 1) / (N_PERM + 1)), 4),
           "direction_hits": int((model_dir[moves] == yt[moves]).sum()), "moves": int(moves.sum()),
           "move_calls_50": int(((pm >= 0.5) & moves).sum()), "false_alarms_50": int(((pm >= 0.5) & ~moves).sum())}
    out["works"] = bool(all(sc["model"] < sc[k] for k in ("hold", "repeat", "base_rates")) and out["permutation_p"] < 0.05)
    th = fit(X, y)
    out["full_fit"] = {"k1": round(float(th[0]), 3), "k2": round(float(th[0] + np.exp(th[1])), 3),
                       "b": [round(float(b), 3) for b in th[2:]]}
    path = [{"date": D.date[t], "infl": round(D.infl[t], 2), "y": ["cut", "hold", "hike"][yt[i]],
             "p_cut": round(float(P[i, 0]), 3), "p_hold": round(float(P[i, 1]), 3), "p_hike": round(float(P[i, 2]), 3)}
            for i, t in enumerate(test)]
    return out, path


def main():
    D = data()
    res = {"spec": "model/SPEC_v6.md", "run_date": str(date.today()), "meetings": len(D),
           "counts": {k: int(v) for k, v in zip(["cut", "hold", "hike"], np.bincount(D.y, minlength=3))}}
    for name, cols in (("primary", ["x"]), ("R1_last_direction", ["x", "last_dir"])):
        o, p = run(D, cols)
        res[name] = {"scores": o, "path": p}
        print(name, json.dumps(o, indent=1))
    print(pd.DataFrame(res["primary"]["path"]).query("y != 'hold'").to_string(index=False))
    (ROOT / "model" / "results_v6.json").write_text(json.dumps(res, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
