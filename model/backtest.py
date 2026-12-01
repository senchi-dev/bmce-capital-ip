"""Walk-forward backtest engine. v1 follows model/SPEC_v1.md, v2 follows model/SPEC_v2.md; do not edit a design here.

Run:  python3 model/backtest_v1.py [v1|v2]      (writes model/results_<variant>.json)
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import requests
from scipy.stats import beta

sys.path.insert(0, str(Path(__file__).parent))
from firth import firth_logit, predict  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
CPI_CACHE = ROOT / "model" / "imf_cpi_mar.csv"
IMF_URL = "https://api.imf.org/external/sdmx/3.0/data/dataflow/IMF.STA/CPI/+/MAR.CPI._T.IX.M"

SAMPLE_START = "2008-01-01"
TEST_START = "2013-01-01"
REF = 2.0
LAG = 2
CLIP = 0.01
N_PERM = 10_000


def load_cpi():
    try:
        j = requests.get(IMF_URL, headers={"Accept": "application/json"}, timeout=60).json()
        tv = j["data"]["structures"][0]["dimensions"]["observation"][0]["values"]
        obs = list(j["data"]["dataSets"][0]["series"].values())[0]["observations"]
        s = pd.Series({tv[int(k)]["value"].replace("-M", "-"): float(v[0])
                       for k, v in obs.items() if v[0] is not None}).sort_index()
        s.rename_axis("month").rename("cpi").to_csv(CPI_CACHE)
    except Exception as e:  # offline: use the cached copy
        print("IMF fetch failed, using cache:", e)
    s = pd.read_csv(CPI_CACHE, index_col=0)["cpi"]
    s.index = pd.PeriodIndex(s.index, freq="M")
    return s


def clopper_pearson(k, n, a=0.05):
    if n == 0:
        return (float("nan"), float("nan"))
    lo = 0.0 if k == 0 else beta.ppf(a / 2, k, n - k + 1)
    hi = 1.0 if k == n else beta.ppf(1 - a / 2, k + 1, n - k)
    return (round(float(lo), 3), round(float(hi), 3))


def brier(p, y):
    return float(np.mean((p - y) ** 2))


def logloss(p, y):
    p = np.clip(p, CLIP, 1 - CLIP)
    return float(-np.mean(y * np.log(p) + (1 - y) * np.log(1 - p)))


def main(variant="v1"):
    cpi = load_cpi()
    infl = (cpi / cpi.shift(12) - 1) * 100

    d = pd.read_csv(ROOT / "data" / "Decisions_BAM.csv", parse_dates=["date"]).sort_values("date")
    d["chg"] = d["taux"].diff()
    d = d[d["date"] >= SAMPLE_START].reset_index(drop=True)
    d["y"] = (d["chg"] != 0).astype(int)
    d["infl_month"] = d["date"].dt.to_period("M") - LAG
    d["infl"] = d["infl_month"].map(infl)
    assert d["infl"].notna().all(), d[d["infl"].isna()]
    if variant == "v1":
        d["x"] = (d["infl"] - REF).abs()
    elif variant == "v2":
        # key rate in force in each month (last decision on or before month end), minus inflation
        dec = pd.read_csv(ROOT / "data" / "Decisions_BAM.csv", parse_dates=["date"]).sort_values("date")
        months = pd.period_range("2007-01", infl.index.max(), freq="M")
        rate_m = pd.Series([dec.loc[dec["date"] <= m.end_time, "taux"].iloc[-1] for m in months], index=months)
        real_m = rate_m - infl.reindex(months)
        prev_rate = []
        for D in d["date"]:
            before = dec.loc[dec["date"] < D, "taux"]
            prev_rate.append(float(before.iloc[-1]))
        d["real"] = np.array(prev_rate) - d["infl"]
        d["neutral"] = [float(real_m[: m].mean()) for m in d["infl_month"]]
        d["x"] = (d["real"] - d["neutral"]).abs()
    else:
        raise ValueError(variant)

    X = np.column_stack([np.ones(len(d)), d["x"]])
    y = d["y"].to_numpy(float)
    test_idx = d.index[d["date"] >= TEST_START]

    rows = []
    for t in test_idx:
        b = firth_logit(X[:t], y[:t])
        rows.append({
            "date": d.at[t, "date"].strftime("%Y-%m-%d"),
            "infl_month": str(d.at[t, "infl_month"]),
            "infl": round(float(d.at[t, "infl"]), 2),
            "x": round(float(d.at[t, "x"]), 2),
            **({"real": round(float(d.at[t, "real"]), 2), "neutral": round(float(d.at[t, "neutral"]), 2)} if variant == "v2" else {}),
            "y": int(y[t]),
            "change": float(d.at[t, "chg"]),
            "p_model": float(predict(b, X[t:t + 1])[0]),
            "p_hold": 0.0,
            "p_repeat": float(y[t - 1]),
            "p_coin": float(y[:t].mean()),
            "b0": float(b[0]), "b1": float(b[1]),
        })
    r = pd.DataFrame(rows)
    yt = r["y"].to_numpy(float)

    scores = {}
    for k in ["p_model", "p_hold", "p_repeat", "p_coin"]:
        p = r[k].to_numpy(float)
        pred = p >= 0.5
        tp = int(((pred == 1) & (yt == 1)).sum())
        fp = int(((pred == 1) & (yt == 0)).sum())
        scores[k] = {
            "brier": round(brier(p, yt), 4),
            "logloss": round(logloss(p, yt), 4),
            "moves_caught": tp, "moves": int(yt.sum()),
            "recall_ci95": clopper_pearson(tp, int(yt.sum())),
            "false_alarms": fp,
        }

    # Permutation test on the model's Brier score
    rng = np.random.default_rng(42)
    pm = r["p_model"].to_numpy(float)
    real = brier(pm, yt)
    perm = np.array([brier(pm, rng.permutation(yt)) for _ in range(N_PERM)])
    p_value = float((np.sum(perm <= real) + 1) / (N_PERM + 1))

    # Direction rule: same sign as the previous move (previous moves counted over the whole history)
    full = pd.read_csv(ROOT / "data" / "Decisions_BAM.csv", parse_dates=["date"]).sort_values("date")
    full["chg"] = full["taux"].diff()
    moves = full[full["chg"].fillna(0) != 0].reset_index(drop=True)
    moves["prev_sign"] = np.sign(moves["chg"]).shift(1)
    tm = moves[moves["date"] >= TEST_START]
    dir_hits = int((np.sign(tm["chg"]) == tm["prev_sign"]).sum())

    final = firth_logit(X, y)
    beat_all = all(scores["p_model"]["brier"] < scores[k]["brier"] for k in ["p_hold", "p_repeat", "p_coin"])
    out = {
        "spec": f"model/SPEC_{variant}.md",
        "run_date": pd.Timestamp.today().strftime("%Y-%m-%d"),
        "sample": {"meetings": len(d), "moves": int(y.sum()), "start": SAMPLE_START},
        "test": {"meetings": len(r), "moves": int(yt.sum()), "start": r["date"].iloc[0], "end": r["date"].iloc[-1]},
        "scores": scores,
        "permutation": {"brier_model": round(real, 4), "p_value": round(p_value, 4), "n": N_PERM,
                        "perm_brier_median": round(float(np.median(perm)), 4)},
        "direction_rule": {"hits": dir_hits, "moves": len(tm), "ci95": clopper_pearson(dir_hits, len(tm))},
        "final_fit_all_data": {"b0": round(float(final[0]), 3), "b1": round(float(final[1]), 3)},
        "verdict": {"beats_all_benchmarks": beat_all, "significant": p_value < 0.05,
                    "works": bool(beat_all and p_value < 0.05)},
        "predictions": r.round(4).to_dict(orient="records"),
    }
    (ROOT / "model" / f"results_{variant}.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in out.items() if k != "predictions"}, indent=1))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "v1")
