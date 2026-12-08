"""v5: Bayesian logistic regression (Gelman et al. 2008 default prior), move vs hold. Follows model/SPEC_v5.md.

Run:  python3 model/bayes_v5.py        (writes model/results_v5.json)
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.optimize import minimize

sys.path.insert(0, str(Path(__file__).parent))
from backtest import clopper_pearson, brier, logloss, load_cpi, SAMPLE_START, TEST_START, REF, LAG, N_PERM  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
BURN, KEEP, SEED = 1000, 5000, 42
V1_BRIER = 0.1523


def log_post(b, Z, y):
    z = Z @ b
    ll = np.sum(y * z - np.logaddexp(0, z))
    lp = -np.log1p((b[0] / 10) ** 2) - np.sum(np.log1p((b[1:] / 2.5) ** 2))
    return ll + lp


def scale(Xtr, Xnew, binary):
    Ztr, Znew = [np.ones(len(Xtr))], [np.ones(len(Xnew))]
    for j, isbin in enumerate(binary):
        mu = Xtr[:, j].mean()
        sd = 1.0 if isbin else 2 * Xtr[:, j].std()
        Ztr.append((Xtr[:, j] - mu) / sd)
        Znew.append((Xnew[:, j] - mu) / sd)
    return np.column_stack(Ztr), np.column_stack(Znew)


def posterior(Z, y, rng):
    f = lambda b: -log_post(b, Z, y)
    m = minimize(f, np.zeros(Z.shape[1]), method="BFGS")
    cov = m.hess_inv * 2.4 ** 2 / Z.shape[1]
    L = np.linalg.cholesky(cov + 1e-9 * np.eye(len(cov)))
    b, lp = m.x.copy(), -m.fun
    draws, acc = [], 0
    for it in range(BURN + KEEP):
        cand = b + L @ rng.standard_normal(len(b))
        lc = log_post(cand, Z, y)
        if np.log(rng.random()) < lc - lp:
            b, lp = cand, lc
            acc += it >= BURN
        if it >= BURN:
            draws.append(b.copy())
    return np.array(draws), acc / KEEP


def run(d, cols, binary, rng):
    X = d[cols].to_numpy(float)
    y = d["y"].to_numpy(float)
    rows, accs = [], []
    for t in d.index[d["date"] >= TEST_START]:
        Ztr, Zt = scale(X[:t], X[t:t + 1], binary)
        draws, acc = posterior(Ztr, y[:t], rng)
        accs.append(acc)
        p = float(np.mean(1 / (1 + np.exp(-(draws @ Zt[0])))))
        rows.append({"date": d.at[t, "date"].strftime("%Y-%m-%d"), "infl": round(float(d.at[t, "infl"]), 2),
                     "gap": round(float(d.at[t, "gap"]), 2), "prev_move": int(d.at[t, "prev_move"]), "y": int(y[t]),
                     "p_model": p, "p_hold": 0.0, "p_repeat": float(y[t - 1]), "p_coin": float(y[:t].mean())})
    return pd.DataFrame(rows), float(np.mean(accs))


def scores_of(r):
    yt = r["y"].to_numpy(float)
    out = {}
    for k in ["p_model", "p_hold", "p_repeat", "p_coin"]:
        p = r[k].to_numpy(float)
        pred = p >= 0.5
        tp, fp = int((pred & (yt == 1)).sum()), int((pred & (yt == 0)).sum())
        out[k] = {"brier": round(brier(p, yt), 4), "logloss": round(logloss(p, yt), 4), "moves_caught": tp,
                  "moves": int(yt.sum()), "recall_ci95": clopper_pearson(tp, int(yt.sum())), "false_alarms": fp}
    return out


def main():
    cpi = load_cpi()
    infl = (cpi / cpi.shift(12) - 1) * 100
    d = pd.read_csv(ROOT / "data" / "Decisions_BAM.csv", parse_dates=["date"]).sort_values("date")
    d["chg"] = d["taux"].diff()
    d["prev_move"] = (d["chg"].shift(1).fillna(0) != 0).astype(int)
    d = d[d["date"] >= SAMPLE_START].reset_index(drop=True)
    d["y"] = (d["chg"] != 0).astype(int)
    d["infl"] = (d["date"].dt.to_period("M") - LAG).map(infl)
    assert d["infl"].notna().all()
    d["gap"] = (d["infl"] - REF).abs()

    rng = np.random.default_rng(SEED)
    r, acc = run(d, ["gap", "prev_move"], [False, True], rng)
    s = scores_of(r)
    yt, pm = r["y"].to_numpy(float), r["p_model"].to_numpy(float)
    real = brier(pm, yt)
    prng = np.random.default_rng(SEED)
    perm = np.array([brier(pm, prng.permutation(yt)) for _ in range(N_PERM)])
    p_value = float((np.sum(perm <= real) + 1) / (N_PERM + 1))
    ex = ~r["date"].between("2022-09-01", "2023-03-31")
    v1 = pd.DataFrame(json.loads((ROOT / "model" / "results_v1.json").read_text())["predictions"])
    v1_ex = brier(v1.loc[ex.values, "p_model"].to_numpy(float), yt[ex.values])

    r1, _ = run(d, ["gap"], [False], np.random.default_rng(SEED))
    Zall, _ = scale(d[["gap", "prev_move"]].to_numpy(float), d[["gap", "prev_move"]].to_numpy(float)[:1], [False, True])
    draws, _ = posterior(Zall, d["y"].to_numpy(float), np.random.default_rng(SEED))
    sd_gap = 2 * d["gap"].std(ddof=0)
    coef = {"gap_per_point": draws[:, 1] / sd_gap, "prev_move": draws[:, 2]}
    post = {k: {"mean": round(float(v.mean()), 3), "ci90": [round(float(q), 3) for q in np.percentile(v, [5, 95])],
                "prob_positive": round(float((v > 0).mean()), 3)} for k, v in coef.items()}

    beats = all(s["p_model"]["brier"] < s[k]["brier"] for k in ["p_hold", "p_repeat", "p_coin"]) and s["p_model"]["brier"] < V1_BRIER
    out = {"spec": "model/SPEC_v5.md", "run_date": pd.Timestamp.today().strftime("%Y-%m-%d"),
           "test": {"meetings": len(r), "moves": int(yt.sum())}, "scores": s, "v1_brier": V1_BRIER,
           "permutation": {"brier_model": round(real, 4), "p_value": round(p_value, 4), "n": N_PERM},
           "without_2022_23": {"v5": round(brier(pm[ex.values], yt[ex.values]), 4), "v1": round(v1_ex, 4),
                               "coin": round(brier(r.loc[ex, "p_coin"].to_numpy(float), yt[ex.values]), 4)},
           "R1_gap_only": scores_of(r1)["p_model"], "posterior_all_data": post, "mcmc_acceptance": round(acc, 2),
           "verdict": {"beats_all_benchmarks_incl_v1": bool(beats), "significant": p_value < 0.05,
                       "works": bool(beats and p_value < 0.05)},
           "predictions": r.round(4).to_dict(orient="records")}
    (ROOT / "model" / "results_v5.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in out.items() if k != "predictions"}, indent=1))
    print(r[r.y == 1][["date", "gap", "prev_move", "p_model"]].round(2).to_string(index=False))
    print("Highest p on holds:\n", r[r.y == 0].nlargest(6, "p_model")[["date", "gap", "prev_move", "p_model"]].round(2).to_string(index=False))


if __name__ == "__main__":
    main()
