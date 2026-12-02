"""v4: BAM's revealed policy rule, re-estimated on its own inflation forecasts. Follows model/SPEC_v4.md.

Run:  python3 model/rule_v4.py        (writes model/results_v4.json)
"""
import json
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import beta

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import bam_series  # noqa: E402

FC = ROOT / "model" / "bam_inflation_forecasts.csv"
OUT = ROOT / "model" / "results_v4.json"
N_TRAIN = 16
MOVE_CALL_BP = 12.5


def clopper_pearson(k, n, a=0.05):
    if n == 0:
        return [None, None]
    lo = 0.0 if k == 0 else beta.ppf(a / 2, k, n - k + 1)
    hi = 1.0 if k == n else beta.ppf(1 - a / 2, k + 1, n - k)
    return [round(float(lo), 3), round(float(hi), 3)]


def table(weighted=True):
    fc = pd.read_csv(FC)
    dec = bam_series.decisions()
    rows = []
    for r in fc.itertuples():
        m = date.fromisoformat(r.meeting)
        near = [k for k, (d, _) in enumerate(dec) if abs((date.fromisoformat(d) - m).days) <= 7]
        if len(near) != 1 or near[0] == 0:
            raise ValueError(f"{r.meeting}: {len(near)} decisions within 7 days")
        k = near[0]
        M = m.month
        if not weighted:
            f = r.f_next if not pd.isna(r.f_next) else r.f_6q
        elif pd.isna(r.f_next):
            f = r.f_6q
        elif M == 12:
            f = r.f_next
        else:
            f = (12 - M) / 12 * r.f_year + M / 12 * r.f_next
        if pd.isna(f):
            raise ValueError(f"{r.meeting}: no forecast")
        rows.append({"meeting": r.meeting, "i_prev": dec[k - 1][1], "i": dec[k][1], "f": float(f), "approx": int(r.approx)})
    return pd.DataFrame(rows)


def ols(d):
    X = np.column_stack([np.ones(len(d)), d.i_prev, d.f])
    coef, *_ = np.linalg.lstsq(X, d.i.values, rcond=None)
    return coef


def walk(d):
    preds = []
    for t in range(N_TRAIN, len(d)):
        a, rho, b = ols(d.iloc[:t])
        x = d.iloc[t]
        preds.append({"meeting": x.meeting, "i_prev": x.i_prev, "i": x.i, "f": x.f,
                      "pred": float(a + rho * x.i_prev + b * x.f), "a": float(a), "rho": float(rho), "b": float(b)})
    p = pd.DataFrame(preds)
    bp = lambda e: float(np.sqrt(np.mean(np.square(e))) * 100)
    move = (p.i - p.i_prev).abs() > 1e-9
    call = (p.pred - p.i_prev).abs() * 100 >= MOVE_CALL_BP
    right = call & move & (np.sign(p.pred - p.i_prev) == np.sign(p.i - p.i_prev))
    caught, n_moves = int(right.sum()), int(move.sum())
    fa, n_holds = int((call & ~move).sum()), int((~move).sum())
    s = {"rmse_rule_bp": round(bp(p.pred - p.i), 1), "rmse_rw_bp": round(bp(p.i_prev - p.i), 1),
         "test_meetings": len(p), "moves": n_moves, "moves_caught": caught, "caught_ci95": clopper_pearson(caught, n_moves),
         "false_alarms": fa, "holds": n_holds, "false_alarm_ci95": clopper_pearson(fa, n_holds)}
    s["passes"] = bool(s["rmse_rule_bp"] < s["rmse_rw_bp"] and caught * 2 >= n_moves)
    return p, s


def main():
    out = {"spec": "model/SPEC_v4.md", "run_date": str(date.today()), "n_train": N_TRAIN}
    for name, w in (("primary", True), ("R1_next_year", False)):
        d = table(w)
        p, s = walk(d)
        a, rho, b = ols(d)
        full = {"a": round(float(a), 3), "rho": round(float(rho), 3), "b": round(float(b), 3),
                "long_run_response": round(float(b / (1 - rho)), 2), "long_run_intercept": round(float(a / (1 - rho)), 2)}
        out[name] = {"scores": s, "full_sample": full,
                     "path": [{k: (round(v, 4) if isinstance(v, float) else v) for k, v in x.items()} for x in p.to_dict("records")]}
        print(name, s, full)
    print(pd.DataFrame(out["primary"]["path"])[["meeting", "i_prev", "i", "f", "pred"]].to_string(index=False))
    OUT.write_text(json.dumps(out, indent=1), encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())
