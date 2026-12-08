"""EXPLORATION (not a frozen test): several inputs at once, several ways to set the coefficients.

Question asked by Marwane on 2026-12-08: why one input per version? What happens with the most correlated inputs
together, and with different coefficients?

Target: change of the key rate at each Council meeting, in basis points (0 = hold). Inputs at month M-2 for a meeting
in month M (published before the meeting). Meetings from 2008; walk-forward test from 2013 (learn on past meetings only).
Score: RMSE in bp vs "no change", moves called in the right direction (|prediction| >= 12.5 bp), false alarms.

Run: python3 model/explore_multi.py   (writes model/explore_multi.json)
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import bam_series  # noqa: E402

TEST_FROM = "2013-01-01"
CALL_BP = 12.5
F = pd.read_csv(ROOT / "public" / "features.csv")
F.index = pd.PeriodIndex(F.pop("Date").astype(str), freq="M")


def col(name):
    return F[[c for c in F.columns if c.startswith(name)][0]]


def inputs():
    cpi = pd.read_csv(ROOT / "model" / "imf_cpi_mar.csv", index_col=0)["cpi"]
    cpi.index = pd.PeriodIndex(cpi.index, freq="M")
    infl = (cpi / cpi.shift(12) - 1) * 100
    rate = col("Taux directeur BAM").ffill()
    X = pd.DataFrame({
        "Inflation Maroc": infl,
        "Taux réel (directeur - inflation)": rate - infl,
        "Inflation zone euro": col("Inflation zone euro"),
        "Inflation US": col("Inflation US"),
        "Fed, variation sur 1 an": col("Taux directeur FED").diff(12),
        "BCE, variation sur 1 an": col("Taux directeur BCE (Depot)").diff(12),
        "Brent, variation sur 1 an (%)": col("Petrole Brent").pct_change(12) * 100,
        "Prix alimentaires mondiaux": col("Indice prix alimentaires mondiaux"),
        "Incertitude mondiale, var. 1 an": col("Incertitude politique").pct_change(12) * 100,
        "Chômage Maroc, var. 1 an": col("Marché du travail (chômage & activité) (Taux de chômage)").ffill(limit=12).diff(12),
        "EUR/USD": col("Change EUR / USD"),
    })
    return X


def meetings(X):
    dec = bam_series.decisions()
    rows = []
    for k in range(1, len(dec)):
        d, v = dec[k]
        if d < "2008-01-01":
            continue
        m = pd.Period(d[:7], "M") - 2
        if m not in X.index or X.loc[m].isna().any():
            raise ValueError(f"{d}: missing input at {m}: {X.loc[m][X.loc[m].isna()].index.tolist() if m in X.index else 'month'}")
        rows.append({"date": d, "y": (v - dec[k - 1][1]) * 100, **X.loc[m].to_dict()})
    return pd.DataFrame(rows)


def fit_predict(train, test_row, cols, lam=0.0):
    Xt = train[cols].values
    mu, sd = Xt.mean(0), Xt.std(0)
    sd[sd == 0] = 1
    Z = (Xt - mu) / sd
    A = np.column_stack([np.ones(len(Z)), Z])
    P = np.eye(A.shape[1]) * lam
    P[0, 0] = 0                                   # never shrink the constant
    beta = np.linalg.solve(A.T @ A + P, A.T @ train.y.values)
    z = (test_row[cols].values.astype(float) - mu) / sd
    in_fit = A @ beta
    r2 = 1 - np.sum((train.y - in_fit) ** 2) / np.sum((train.y - train.y.mean()) ** 2)
    return float(beta[0] + z @ beta[1:]), float(r2)


def rank(train, cols):
    r = {c: abs(np.corrcoef(train[c], train.y)[0, 1]) for c in cols}
    return sorted(cols, key=lambda c: -r[c])


def score(p, y):
    p, y = np.array(p), np.array(y)
    move = y != 0
    call = np.abs(p) >= CALL_BP
    right = call & move & (np.sign(p) == np.sign(y))
    return {"rmse": round(float(np.sqrt(np.mean((p - y) ** 2))), 1), "caught": int(right.sum()), "moves": int(move.sum()),
            "false_alarms": int((call & ~move).sum()), "holds": int((~move).sum())}


def run():
    X = inputs()
    D = meetings(X)
    cols = list(X.columns)
    test_idx = [i for i in range(len(D)) if D.date[i] >= TEST_FROM]
    full_rank = rank(D, cols)                       # uses the test period too: leaks the answer
    base = score([0.0] * len(test_idx), D.y[test_idx])
    out = {"meetings": len(D), "test_meetings": len(test_idx), "moves_all": int((D.y != 0).sum()),
           "full_sample_ranking": [(c, round(float(np.corrcoef(D[c], D.y)[0, 1]), 3)) for c in full_rank],
           "no_change": base, "runs": []}

    def walk(label, pick, lam=0.0):
        preds, r2s = [], []
        for i in test_idx:
            tr = D.iloc[:i]
            c = pick(tr)
            p, r2 = fit_predict(tr, D.iloc[i], c, lam)
            preds.append(p)
            r2s.append(r2)
        s = score(preds, D.y[test_idx])
        s.update(label=label, in_sample_r2=round(float(np.mean(r2s)), 2))
        out["runs"].append(s)
        print(f"{label:58s} RMSE {s['rmse']:5.1f} pb | mouvements {s['caught']}/{s['moves']} | fausses alertes {s['false_alarms']}/{s['holds']} | R2 en echantillon {s['in_sample_r2']:.2f}")

    print(f"{'Aucun changement':58s} RMSE {base['rmse']:5.1f} pb | mouvements 0/{base['moves']}")
    for k in range(1, 9):
        walk(f"A. top {k}, classement sur toute la periode (triche)", lambda tr, k=k: full_rank[:k])
    for k in range(1, 9):
        walk(f"B. top {k}, classement sur le passe seulement", lambda tr, k=k: rank(tr, cols)[:k])
    for lam in (0.0, 1.0, 5.0, 20.0, 100.0):
        walk(f"C. les 11 inputs, coefficients retrecis (lambda {lam:g})", lambda tr: cols, lam)
    walk("D. inflation Maroc + taux reel (theorie de Taylor)", lambda tr: ["Inflation Maroc", "Taux réel (directeur - inflation)"])
    walk("E. inflation Maroc + inflation zone euro + Fed", lambda tr: ["Inflation Maroc", "Inflation zone euro", "Fed, variation sur 1 an"])
    (ROOT / "model" / "explore_multi.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print("\nClassement sur toute la periode:", [(c[:25], r) for c, r in out["full_sample_ranking"]])
    print("Correlations entre inputs (top 4):")
    print(D[full_rank[:4]].corr().round(2).to_string())


if __name__ == "__main__":
    run()
