"""Verification du desk (python3 tests/test_desk.py). Aucune dependance hors requirements + node.

1. Interpolation de courbe : desk.curve_rate == prCurveRate (pricer.js) sur tout l'historique en cache.
2. Prix -> taux : le prix plein recalcule par prPrice (pricer.js, annexe II.2.N) au taux implicite
   egale prix pied de coupon + coupon couru, pour toutes les lignes cotees en prix.
3. Nelson-Siegel : parametres retrouves exactement sur une courbe synthetique.
4. Parsing des adjudications : sommes par ligne == ligne Total publiee par BAM.
5. Invariants d'adjudication : queue >= 0, taux de couverture >= 1, prix limite <= prix moyen.
6. Coherence avec BAM : taux implicite de la ligne 11/10/2032 (reglement 16/11/2026) vs taux de reference BAM.
7. Parsers sur pages enregistrees : formats de nombres, pas de tableau un jour ferie.
"""
import json
import subprocess
import sys
import tempfile
import warnings
from datetime import date
from pathlib import Path

warnings.filterwarnings("ignore")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np  # noqa: E402

import desk  # noqa: E402

FAIL = []


def check(cond, msg):
    if not cond:
        FAIL.append(msg)
        print("  FAIL", msg)


def node(cases_js, payload):
    """Execute pricer.js dans node avec un CURVE donne et renvoie le resultat JSON du code fourni."""
    src = (ROOT / "pricer.js").read_text(encoding="utf-8")
    prog = f"""
const vm=require('vm'); const fs=require('fs');
const payload=JSON.parse(fs.readFileSync(process.argv[2],'utf8'));
const ctx={{LANG:'fr', locale:()=>'fr-FR', CURVE:null, document:{{}}, console}};
vm.createContext(ctx);
vm.runInContext({json.dumps(src)}+"\\nglobalThis.__api={{prCurveRate,prPrice,prAnalyze,prParseISO}};", ctx);
const api=ctx.__api; const out=[];
{cases_js}
process.stdout.write(JSON.stringify(out));
"""
    with tempfile.TemporaryDirectory() as td:
        pj, pp = Path(td) / "p.js", Path(td) / "in.json"
        pj.write_text(prog, encoding="utf-8")
        pp.write_text(json.dumps(payload), encoding="utf-8")
        r = subprocess.run(["node", str(pj), str(pp)], capture_output=True, text=True, timeout=300)
        if r.returncode:
            raise RuntimeError(r.stderr)
        return json.loads(r.stdout)


cache = json.loads((ROOT / "data" / "desk_cache.json").read_text(encoding="utf-8"))
curves = {k: v for k, v in cache["curve"].items() if v}
auctions = {k: v for k, v in cache["auction"].items() if v}
print(f"cache : {len(curves)} courbes, {len(auctions)} adjudications")

# ------------------------------------------------------------------ 1. interpolation
print("1. interpolation courbe vs pricer.js")
ms = list(range(1, 400)) + list(range(400, 13000, 7))
py = {d: [desk.curve_rate(desk.curve_points(curves[d]), m) for m in ms] for d in curves}
js = node("""
for(const d of Object.keys(payload.curves)){
  ctx.CURVE={date:d, points:payload.curves[d]};
  out.push([d, payload.ms.map(m=>{ const r=vm.runInContext('prCurveRate('+m+')',ctx); return r?r.r:null; })]);
}""", {"curves": curves, "ms": ms})
n = bad = 0
for d, arr in js:
    for m, a, b in zip(ms, py[d], arr):
        n += 1
        if a is None or b is None or abs(a - b) > 1e-12:
            bad += 1
            if bad <= 10:
                print(f"   ecart {d} m={m} : python {a} / js {b}")
check(bad == 0, f"interpolation : {bad} ecarts sur {n} points")
print(f"   {n} points compares, {bad} ecart")

# ------------------------------------------------------------------ 2. prix -> taux
print("2. prix -> taux vs prPrice (pricer.js)")
cases = []
for s_iso, a in auctions.items():
    s = date.fromisoformat(s_iso)
    for r in a["rows"]:
        vals = [v for v in (r["min"], r["max"], r["limit"], r["wavg"]) if v is not None]
        if not vals or max(vals) <= 20 or r["coupon"] is None:
            continue
        mat = desk.fr_date(r["maturity"])
        for px in (r["min"], r["max"], r["limit"], r["wavg"]):
            if px is None:
                continue
            y = desk.price_to_yield(s, mat, r["coupon"], px)
            em = desk.add_years(desk.coupon_dates(s, mat)[0], -2)   # ligne normale emise avant val, maturite initiale > 1 an
            cases.append({"val": s_iso, "mat": mat.isoformat(), "em": em.isoformat(), "tf": r["coupon"] / 100,
                          "y": y, "target": px + desk.accrued(s, mat, r["coupon"])})
res = node("""
for(const c of payload.cases){
  const q={N:100, tf:c.tf, em:api.prParseISO(c.em), mat:api.prParseISO(c.mat), c1:null, val:api.prParseISO(c.val)};
  const an=api.prAnalyze(q);
  if(an.err && an.err.length){ out.push({err:an.err}); continue; }
  out.push({f:an.f, P:api.prPrice(q,an,c.y).P});
}""", {"cases": cases})
worst = 0
for c, r in zip(cases, res):
    if "f" not in r:
        check(False, f"prAnalyze refuse le cas {c} : {r}")
        continue
    worst = max(worst, abs(r["P"] - c["target"]))
    check(r["f"] in ("2", "4.1"), f"formule inattendue {r['f']} pour {c}")
check(worst < 1e-8, f"prix -> taux : ecart max {worst}")
print(f"   {len(cases)} prix verifies, ecart max {worst:.2e} (pour 100 de nominal)")

# ------------------------------------------------------------------ 3. Nelson-Siegel
print("3. Nelson-Siegel synthetique")
t = np.array([0.15, 0.3, 0.7, 1.2, 3.4, 5.4, 8.6, 12.6, 18.7, 28.4])
tau0 = float(desk.TAUS[400])
beta0 = np.array([4.8, -2.6, 1.1])
y = desk.ns_basis(t, tau0) @ beta0
f = desk.ns_fit(t, y)
check(abs(f["tau"] - tau0) < 1e-12 and np.allclose(f["beta"], beta0, atol=1e-9) and f["rmse_bp"] < 1e-7,
      f"NS non retrouve : {f}")
print(f"   tau {f['tau']:.4f} (attendu {tau0:.4f}), betas {np.round(f['beta'], 6)}, RMSE {f['rmse_bp']:.1e} pb")
yb = y.copy(); yb[6] += 0.10                     # une ligne 10 pb trop haute
fb = desk.ns_fit(t, yb)
rb = (yb - desk.ns_eval(fb, t)) * 100
check(int(np.argmax(rb)) == 6, "la ligne choquee n'est pas la plus cheap")
print(f"   choc +10 pb sur la ligne 7 : residu le plus eleve sur la ligne {int(np.argmax(rb)) + 1} ({rb.max():.1f} pb)")

# ------------------------------------------------------------------ 4/5. adjudications
print("4-5. adjudications : totaux et invariants")
for s_iso, a in sorted(auctions.items()):
    M = desk.auction_metrics(s_iso, a, curves)
    tb = a["total"]
    check(tb is not None and abs(M["bids"] - (tb["bids"] or 0)) < 0.005 and abs(M["allotted"] - (tb["allotted"] or 0)) < 0.005,
          f"{s_iso} : totaux {M['bids']}/{M['allotted']} vs BAM {tb}")
    for r in M["rows"]:
        if r["allotted"]:
            check(r["cover"] >= 1 - 1e-12, f"{s_iso} {r['tenor']} couverture < 1")
            check(r["tail_bp"] >= -1e-6, f"{s_iso} {r['tenor']} queue negative {r['tail_bp']}")
            if r["quote"] == "price":
                check(r["limit"] <= r["wavg"] + 1e-12, f"{s_iso} {r['tenor']} prix limite > prix moyen")
            else:
                check(r["limit"] >= r["wavg"] - 1e-12, f"{s_iso} {r['tenor']} taux limite < taux moyen")
            if r["spread_bp"] is not None:
                check(abs(r["spread_bp"]) < 60, f"{s_iso} {r['tenor']} ecart a la courbe suspect {r['spread_bp']:.1f} pb")
print(f"   {len(auctions)} adjudications controlees")

# ------------------------------------------------------------------ 6. coherence BAM
print("6. ligne 11/10/2032 : taux implicite d'adjudication vs taux de reference BAM")
y = desk.price_to_yield(date(2026, 11, 16), date(2032, 10, 11), 2.90, 97.93) * 100
ref = [p["taux"] for p in curves.get("2026-11-27", []) if p["echeance"] == "11/10/2032"]
if ref:
    check(abs(y - ref[0]) < 3, f"11/10/2032 : implicite {y:.3f} vs BAM {ref[0]}")
    print(f"   implicite {y:.3f} % vs reference BAM {ref[0]:.3f} % (27/11/2026)")
else:
    print("   reference BAM du 27/11/2026 hors cache, test saute")

# ------------------------------------------------------------------ 7. parsers
print("7. parsers")
check(desk.parse_num("1 690,00") == 1690.0 and desk.parse_num("2,25 %") == 2.25 and desk.parse_num("-") is None
      and desk.parse_num("99,64\xa0%") == 99.64, "parse_num")
check(desk.parse_ref_curve("<html>pas de tableau</html>") is None, "jour ferie : doit renvoyer None")
check(desk.parse_auction("<html></html>") is None, "pas de reglement : doit renvoyer None")
check(desk.tenor_en("26 semaines") == "26w" and desk.tenor_en("10 ans") == "10y", "tenor_en")
check(desk._bp(0.04, "fr") == "0,0 pb" and desk._bp(-0.06, "en") == "−0.1 bp" and desk._bp(3, "fr", 0) == "+3 pb",
      "formatage pb")
check(desk._f(-1.25, 1, "fr") in ("−1,2", "−1,3") and desk._f(9455, 0, "fr") == "9 455", "formatage nombres")

print()
if FAIL:
    print(f"{len(FAIL)} ECHEC(S)")
    sys.exit(1)
print("TOUS LES TESTS PASSENT")
