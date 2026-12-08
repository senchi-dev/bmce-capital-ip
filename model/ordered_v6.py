"""v6: v5 (Bayesian ordered logit) with core inflation. Follows model/SPEC_v6.md; do not edit the design here.

Run:  python3 model/ordered_v6.py        (writes model/results_v6.json)
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
import ordered_v5 as v5  # noqa: E402
from backtest import clopper_pearson  # noqa: E402

ROOT = v5.ROOT
V5_BRIER3 = 0.3103


def data(core=True):
    d = v5.data()                                   # headline-based v5 table (same decisions, same 'last')
    c = pd.read_csv(ROOT / "model" / "core_inflation_mar.csv", index_col=0)["core_yoy"]
    c.index = pd.PeriodIndex(c.index, freq="M")
    d["core"] = d["infl_month"].map(c)
    d = d[d["core"].notna()].reset_index(drop=True)  # first meeting with core at M-2: 2009-09
    if core:
        d["gap"] = d["core"] - v5.REF
    return d


def score(d, P, test):
    y = d["y"].to_numpy()
    yt = y[test]
    mv = (yt != 1).astype(float)
    moves = np.where(yt != 1)[0]
    return {"brier3": round(v5.brier3(P, yt), 4),
            "brier_move_hold": round(float(np.mean((P[:, 0] + P[:, 2] - mv) ** 2)), 4),
            "direction_hits": int(sum(P[i, yt[i]] > P[i, 2 - yt[i]] for i in moves))}


def main():
    d = data()
    y = d["y"].to_numpy()
    test, P = v5.walk(d)
    yt = y[test]
    bench = {"always_hold": np.tile([0, 1, 0], (len(test), 1)).astype(float),
             "repeat_last": np.eye(3)[y[test - 1]],
             "coin": np.array([np.bincount(y[:t], minlength=3) / t for t in test])}
    sc = {"model": round(v5.brier3(P, yt), 4), **{k: round(v5.brier3(v, yt), 4) for k, v in bench.items()}}
    main_s = score(d, P, test)
    rng = np.random.default_rng(42)
    real = v5.brier3(P, yt)
    perm = np.array([v5.brier3(P, rng.permutation(yt)) for _ in range(v5.N_PERM)])
    p_value = float((np.sum(perm <= real) + 1) / (v5.N_PERM + 1))
    moves = np.where(yt != 1)[0]

    rob = {}
    for name, kw in (("R1_flat_priors", {"prior": False}), ("R2_core_gap_only", {"cols": (0,)})):
        _, Pr = v5.walk(d, **kw)
        rob[name] = score(d, Pr, test)
    dh = data(core=False)
    th, Ph = v5.walk(dh)
    rob["R3_v5_headline_same_sample"] = score(dh, Ph, th)

    final = v5.fit(d[["gap", "last"]].to_numpy(float), y)
    beats = all(sc["model"] < sc[k] for k in bench)
    out = {
        "spec": "model/SPEC_v6.md", "run_date": pd.Timestamp.today().strftime("%Y-%m-%d"),
        "sample": {"meetings": len(d), "moves": int((y != 1).sum()), "start": d.date[0].strftime("%Y-%m-%d")},
        "test": {"meetings": len(test), "moves": len(moves), "start": d.date[test[0]].strftime("%Y-%m-%d"),
                 "end": d.date[test[-1]].strftime("%Y-%m-%d")},
        "brier3": sc, "brier_move_hold": main_s["brier_move_hold"],
        "permutation": {"p_value": round(p_value, 4), "n": v5.N_PERM},
        "direction": {"hits": main_s["direction_hits"], "moves": len(moves),
                      "ci95": clopper_pearson(main_s["direction_hits"], len(moves))},
        "robustness": rob,
        "final_fit_all_data": dict(zip(["b_gap", "b_last", "c1", "c2"], np.round(final, 3).tolist())),
        "verdict": {"beats_benchmarks": beats, "significant": p_value < 0.05, "beats_v5": sc["model"] < V5_BRIER3,
                    "works": bool(beats and p_value < 0.05 and sc["model"] < V5_BRIER3)},
        "predictions": [{"date": d.date[t].strftime("%Y-%m-%d"), "core": round(float(d.core[t]), 2),
                         "infl": round(float(d.infl[t]), 2), "last": d["last"][t], "outcome": int(y[t]) - 1,
                         "p_cut": round(float(p[0]), 3), "p_hold": round(float(p[1]), 3), "p_hike": round(float(p[2]), 3)}
                        for t, p in zip(test, P)],
    }
    (ROOT / "model" / "results_v6.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in out.items() if k != "predictions"}, indent=1))
    pr = pd.DataFrame(out["predictions"])
    print(pr[pr.outcome != 0].to_string(index=False))
    print(pr.tail(4).to_string(index=False))
    c = pd.read_csv(ROOT / "model" / "core_inflation_mar.csv", index_col=0)["core_yoy"]
    print("next council, core Oct 2026 =", c.get("2026-10"), v5.probs(final, np.array([[c.get("2026-10") - 2, -1.0]]))[0].round(3))


if __name__ == "__main__":
    main()
