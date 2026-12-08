"""v5: Bayesian ordered logit (cut / hold / hike). Follows model/SPEC_v5.md; do not edit the design here.

Run:  python3 model/ordered_v5.py        (writes model/results_v5.json)
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import minimize
from scipy.special import expit

sys.path.insert(0, str(Path(__file__).parent))
from backtest import load_cpi, clopper_pearson  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SAMPLE_START, TEST_START, REF, LAG, N_PERM = "2008-01-01", "2013-01-01", 2.0, 2, 10_000
V1_BRIER = 0.1523
# prior means and sds for (b_gap, b_last, c1, c2)
PRIOR_M = np.array([0.5, 1.0, -2.5, 2.5])
PRIOR_S = np.array([0.5, 1.0, 1.0, 1.0])


def probs(theta, X):
    b, c1, c2 = theta[:-2], theta[-2], theta[-1]
    z = X @ b
    pc, ph = expit(c1 - z), expit(c2 - z)
    return np.clip(np.column_stack([pc, ph - pc, 1 - ph]), 1e-12, 1)


def fit(X, y, prior=True, cols=(0, 1)):
    """y in {0,1,2} = cut, hold, hike. Returns the posterior mode (or MLE if prior=False)."""
    idx = list(cols) + [2, 3]
    m, s = PRIOR_M[idx], PRIOR_S[idx]

    def nlp(th):
        if th[-1] <= th[-2]:
            return 1e9
        ll = np.log(probs(th, X)[np.arange(len(y)), y]).sum()
        pen = 0.5 * np.sum(((th - m) / s) ** 2) if prior else 0.0
        return -ll + pen

    r = minimize(nlp, m.copy(), method="Nelder-Mead", options={"maxiter": 20000, "xatol": 1e-7, "fatol": 1e-9})
    r = minimize(nlp, r.x, method="BFGS")
    return r.x


def brier3(P, y):
    Y = np.eye(3)[y]
    return float(np.mean(np.sum((P - Y) ** 2, axis=1)))


def data():
    cpi = load_cpi()
    infl = (cpi / cpi.shift(12) - 1) * 100
    full = pd.read_csv(ROOT / "data" / "Decisions_BAM.csv", parse_dates=["date"]).sort_values("date").reset_index(drop=True)
    full["chg"] = full["taux"].diff().fillna(0)
    last, cur = [], 0.0
    for c in full["chg"]:
        last.append(cur)                       # sign of the most recent move BEFORE this meeting
        if c != 0:
            cur = float(np.sign(c))
    full["last"] = last
    d = full[full["date"] >= SAMPLE_START].reset_index(drop=True)
    d["infl_month"] = d["date"].dt.to_period("M") - LAG
    d["infl"] = d["infl_month"].map(infl)
    assert d["infl"].notna().all(), d[d["infl"].isna()]
    d["gap"] = d["infl"] - REF
    d["y"] = (np.sign(d["chg"]) + 1).astype(int)
    return d


def walk(d, prior=True, cols=(0, 1)):
    X = d[["gap", "last"]].to_numpy(float)[:, list(cols)]
    y = d["y"].to_numpy()
    test = d.index[d["date"] >= TEST_START]
    P = np.array([probs(fit(X[:t], y[:t], prior, cols), X[t:t + 1])[0] for t in test])
    return test, P


def main():
    d = data()
    y = d["y"].to_numpy()
    test, P = walk(d)
    yt = y[test]
    bench = {
        "always_hold": np.tile([0, 1, 0], (len(test), 1)).astype(float),
        "repeat_last": np.eye(3)[y[test - 1]],
        "coin": np.array([np.bincount(y[:t], minlength=3) / t for t in test]),
    }
    sc = {"model": round(brier3(P, yt), 4), **{k: round(brier3(v, yt), 4) for k, v in bench.items()}}
    pmove = P[:, 0] + P[:, 2]
    mv = (yt != 1).astype(float)
    brier_mv = round(float(np.mean((pmove - mv) ** 2)), 4)

    rng = np.random.default_rng(42)
    real = brier3(P, yt)
    perm = np.array([brier3(P, rng.permutation(yt)) for _ in range(N_PERM)])
    p_value = float((np.sum(perm <= real) + 1) / (N_PERM + 1))

    moves = np.where(yt != 1)[0]
    hits = int(sum(P[i, yt[i]] > P[i, 2 - yt[i]] for i in moves))

    rob = {}
    for name, kw in (("R1_flat_priors", {"prior": False}), ("R2_gap_only", {"cols": (0,)})):
        _, Pr = walk(d, **kw)
        rob[name] = {"brier3": round(brier3(Pr, yt), 4),
                     "brier_move_hold": round(float(np.mean((Pr[:, 0] + Pr[:, 2] - mv) ** 2)), 4),
                     "direction_hits": int(sum(Pr[i, yt[i]] > Pr[i, 2 - yt[i]] for i in moves))}

    final = fit(d[["gap", "last"]].to_numpy(float), y)
    beats = all(sc["model"] < sc[k] for k in bench)
    out = {
        "spec": "model/SPEC_v5.md", "run_date": pd.Timestamp.today().strftime("%Y-%m-%d"),
        "sample": {"meetings": len(d), "moves": int((y != 1).sum())},
        "test": {"meetings": len(test), "moves": len(moves), "start": d.date[test[0]].strftime("%Y-%m-%d"),
                 "end": d.date[test[-1]].strftime("%Y-%m-%d")},
        "brier3": sc, "brier_move_hold": {"model": brier_mv, "v1": V1_BRIER},
        "permutation": {"p_value": round(p_value, 4), "n": N_PERM, "perm_median": round(float(np.median(perm)), 4)},
        "direction": {"hits": hits, "moves": len(moves), "ci95": clopper_pearson(hits, len(moves))},
        "robustness": rob,
        "final_fit_all_data": dict(zip(["b_gap", "b_last", "c1", "c2"], np.round(final, 3).tolist())),
        "verdict": {"beats_benchmarks": beats, "significant": p_value < 0.05, "beats_v1": brier_mv < V1_BRIER,
                    "works": bool(beats and p_value < 0.05 and brier_mv < V1_BRIER)},
        "predictions": [{"date": d.date[t].strftime("%Y-%m-%d"), "infl": round(float(d.infl[t]), 2), "last": d["last"][t],
                         "outcome": int(y[t]) - 1, "p_cut": round(float(p[0]), 3), "p_hold": round(float(p[1]), 3),
                         "p_hike": round(float(p[2]), 3)} for t, p in zip(test, P)],
    }
    (ROOT / "model" / "results_v5.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in out.items() if k != "predictions"}, indent=1))
    pr = pd.DataFrame(out["predictions"])
    print(pr[pr.outcome != 0].to_string(index=False))
    print(pr.tail(4).to_string(index=False))


if __name__ == "__main__":
    main()
