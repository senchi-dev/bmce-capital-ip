"""v3: BAM's 2018 New Keynesian policy rule applied out of sample. Follows model/SPEC_v3.md; do not edit the design here.

Run:  python3 model/rule_v3.py        (writes model/data_v3.csv and model/results_v3.json)
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import requests
from scipy.stats import beta

ROOT = Path(__file__).resolve().parent.parent
SNAP = ROOT / "model" / "data_v3.csv"
OUT = ROOT / "model" / "results_v3.json"
API = "https://api.imf.org/external/sdmx/3.0/data/dataflow/IMF.STA"
SERIES = {  # name: (dataflow, version, key)
    "i_pct": ("MFS_IR", "9.0.0", "MAR.MMRT_RT_PT_A_PT.Q"),
    "cpi": ("CPI", "5.0.0", "MAR.CPI._T.SRP_IX.M"),
    "gdp": ("QNEA", "7.0.0", "MAR.B1GQ.Q.SA.XDC.Q"),
    "res": ("MFS_CBS", "24.0.0", "MAR.S121_A_ACO_NRES_CBS.XDC.M"),
}
RHO_I, RHO_PI, RHO_Y, RHO_RES = 0.84, 1.82, 0.57, 0.72      # El Othmani (2018), Table 1, posterior modes
MEAN_FROM, MEAN_TO = "1998Q1", "2016Q4"                       # paper's estimation sample
TEST_FROM, TEST_TO = "2017Q1", "2026Q1"
MOVE_BP = 10
LAMBDA = 1600
MOVES = ["2020-03-17", "2020-06-16", "2022-09-27", "2022-12-20", "2023-03-21", "2024-06-25", "2024-12-17", "2025-03-18"]


def fetch(flow, ver, key):
    j = requests.get(f"{API}/{flow}/{ver}/{key}", headers={"Accept": "application/json"}, timeout=120).json()
    st = j["data"]["structures"][0]
    tv = [v["value"] for v in st["dimensions"]["observation"][0]["values"]]
    obs = list(j["data"]["dataSets"][0]["series"].values())
    if len(obs) != 1:
        raise ValueError(f"{key}: {len(obs)} series instead of 1")
    return {tv[int(k)]: float(v[0]) for k, v in obs[0]["observations"].items() if v[0] is not None}


def to_q(d, monthly):
    if monthly:
        s = pd.Series({pd.Period(k.replace("-M", "-"), "M"): v for k, v in d.items()}).sort_index()
        g = s.groupby(s.index.asfreq("Q"))
        return g.mean()[g.count() == 3]                   # complete quarters only
    return pd.Series({pd.Period(k.replace("-Q", "Q"), "Q"): v for k, v in d.items()}).sort_index()


def hp_cycle(s, lam=LAMBDA):
    y = np.log(s.values)
    n = len(y)
    D = np.zeros((n - 2, n))
    for k in range(n - 2):
        D[k, k:k + 3] = 1.0, -2.0, 1.0
    return pd.Series(y - np.linalg.solve(np.eye(n) + lam * D.T @ D, y), index=s.index)


def load():
    try:
        raw = {k: fetch(*v) for k, v in SERIES.items()}
        q = pd.DataFrame({"i_pct": to_q(raw["i_pct"], False), "cpi": to_q(raw["cpi"], True),
                          "gdp": to_q(raw["gdp"], False), "res": to_q(raw["res"], True)})
        q.index = q.index.astype(str)
        q.rename_axis("quarter").to_csv(SNAP)
    except Exception as e:
        print("IMF fetch failed, using the snapshot:", e)
    q = pd.read_csv(SNAP, index_col=0)
    q.index = pd.PeriodIndex(q.index, freq="Q")
    return q


def build(q):
    d = pd.DataFrame(index=q.index)
    d["i"] = q["i_pct"] / 100
    d["pi"] = q["cpi"] / q["cpi"].shift(4) - 1
    d["y"] = hp_cycle(q["gdp"].dropna()).reindex(q.index)
    d["res"] = hp_cycle(q["res"].dropna()).reindex(q.index)
    return d


def clopper_pearson(k, n, a=0.05):
    if n == 0:
        return [None, None]
    lo = 0.0 if k == 0 else beta.ppf(a / 2, k, n - k + 1)
    hi = 1.0 if k == n else beta.ppf(1 - a / 2, k + 1, n - k)
    return [round(float(lo), 3), round(float(hi), 3)]


def rule_target(d, t, naive, mi, mpi):
    """Rate the rule aims at (before smoothing), in fraction, plus its three contributions."""
    s = t if naive else t + 1
    c = {"inflation": RHO_PI * (d.at[s, "pi"] - mpi), "output": RHO_Y * d.at[t, "y"], "reserves": -RHO_RES * d.at[s, "res"]}
    return mi + sum(c.values()), c


def run(d, naive=False, expanding=False):
    test = pd.period_range(TEST_FROM, TEST_TO, freq="Q")
    rows, prev_dyn = [], d.at[test[0] - 1, "i"]
    for t in test:
        lo = pd.Period(MEAN_FROM, "Q")
        hi = (t - 1) if expanding else pd.Period(MEAN_TO, "Q")
        mi, mpi = d.loc[lo:hi, "i"].mean(), d.loc[lo:hi, "pi"].mean()
        tgt, c = rule_target(d, t, naive, mi, mpi)
        if any(pd.isna(v) for v in c.values()):
            raise ValueError(f"missing input at {t}")
        one = mi + RHO_I * (d.at[t - 1, "i"] - mi) + (1 - RHO_I) * (tgt - mi)
        dyn = mi + RHO_I * (prev_dyn - mi) + (1 - RHO_I) * (tgt - mi)
        prev_dyn = dyn
        rows.append({"q": str(t), "actual": d.at[t, "i"], "prev": d.at[t - 1, "i"], "one_step": one, "dynamic": dyn,
                     "target": tgt, "neutral": mi, **{"c_" + k: v for k, v in c.items()}})
    r = pd.DataFrame(rows)
    bp = lambda x: float(np.sqrt(np.mean(np.square(x))) * 1e4)
    flat = d.at[test[0] - 1, "i"]
    mv = r[(r.actual - r.prev).abs() * 1e4 >= MOVE_BP]
    hits = int((np.sign(mv.one_step - mv.prev) == np.sign(mv.actual - mv.prev)).sum())
    out = {"rmse_rule_bp": round(bp(r.one_step - r.actual), 1), "rmse_rw_bp": round(bp(r.prev - r.actual), 1),
           "direction_hits": hits, "direction_n": int(len(mv)), "direction_ci95": clopper_pearson(hits, len(mv)),
           "rmse_dynamic_bp": round(bp(r.dynamic - r.actual), 1), "rmse_flat_bp": round(bp(flat - r.actual), 1),
           "mean_bias_bp": round(float((r.one_step - r.actual).mean() * 1e4), 1)}
    out["passes"] = bool(out["rmse_rule_bp"] < out["rmse_rw_bp"] and out["direction_n"] > 0 and hits / len(mv) > 0.5)
    return r, out


def main():
    q = load()
    d = build(q)
    print("i, 1998-2016 mean: %.3f%%  ; pi mean: %.3f%%" % (d.loc[MEAN_FROM:MEAN_TO, "i"].mean() * 100,
                                                       d.loc[MEAN_FROM:MEAN_TO, "pi"].mean() * 100))
    res = {}
    for name, kw in (("primary", {}), ("R1_naive", {"naive": True}), ("R2_expanding", {"expanding": True})):
        r, o = run(d, **kw)
        res[name] = {"scores": o, "path": [{k: (round(v, 6) if isinstance(v, float) else v) for k, v in x.items()}
                                          for x in r.to_dict("records")]}
        print(name, o)
    r = pd.DataFrame(res["primary"]["path"]).set_index("q")
    moves = []
    for m in MOVES:
        t = str(pd.Period(m, "Q"))
        x = r.loc[t]
        moves.append({"meeting": m, "quarter": t, "actual_bp": round((x.actual - x.prev) * 1e4, 1),
                      "rule_bp": round((x.one_step - x.prev) * 1e4, 1),
                      "same_sign": bool(np.sign(x.actual - x.prev) == np.sign(x.one_step - x.prev))})
    print(pd.DataFrame(moves).to_string(index=False))
    OUT.write_text(json.dumps({"spec": "model/SPEC_v3.md", "run_date": str(pd.Timestamp.today().date()),
                               "params": {"rho_i": RHO_I, "rho_pi": RHO_PI, "rho_y": RHO_Y, "rho_res": RHO_RES},
                               "test": [TEST_FROM, TEST_TO], "moves": moves, **res}, indent=1), encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())
