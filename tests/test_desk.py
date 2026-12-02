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
print("2a. coupons courus : regle du desk vs montants publies par le Tresor (communiques d'emission)")
notices = json.loads((ROOT / "data" / "tresor_communiques.json").read_text(encoding="utf-8"))["notices"]
n_cc = 0
for nt in notices:
    s = date.fromisoformat(nt["settle"])
    for r in nt["rows"]:
        if r["coupon"] is None:
            continue
        em, mat = desk.fr_date(r["emission"]), desk.fr_date(r["maturity"])
        an = desk.analyze(em, mat, s, desk.first_coupon(em, mat))
        cc = round(desk.accrued(an, r["coupon"] / 100) * 1000, 2)      # DH pour 100 000 de nominal
        n_cc += 1
        check(abs(cc - r["cc"]) < 0.005, f"coupon couru {r['maturity']} {r['coupon']} au {nt['settle']} : {cc} vs Tresor {r['cc']}")
        # contre-epreuve : avec un premier coupon court, la ligne 18/09/2028 ne colle pas
print(f"   {n_cc} coupons courus publies, tous reproduits au centime")
an_short = desk.analyze(date(2026, 10, 19), date(2028, 9, 18), date(2026, 11, 16), date(2027, 9, 18))
check(round(desk.accrued(an_short, 0.023) * 1000, 2) != 175.96, "contre-epreuve : un 1er coupon court ne doit pas reproduire 175,96")

print("2b. registre des lignes")
reg, fs = desk.load_registry(auctions), desk.first_seen(auctions, curves)
for k, v in reg.items():
    check(k not in fs or v["em"] <= fs[k], f"{k} : emission {v['em']} posterieure a sa 1re apparition {fs.get(k)}")
check(reg.get("14/02/2028|2.30", {}).get("em") == date(2026, 8, 10), "14/02/2028 : emission attendue le 10/08/2026")
check(reg.get("22/11/2027|2.30", {}).get("em") == date(2026, 11, 23), "22/11/2027 : emission attendue le 23/11/2026")
check("14/07/2042|3.40" not in reg, "14/07/2042 jamais adjugee : ne doit pas etre au registre")
print(f"   {len(reg)} lignes datees, emission <= 1re apparition pour toutes")

print("2c. prix -> taux : desk.py vs pricer.js (formule, A, prix plein)")
cases = []
for s_iso, a in auctions.items():
    s = date.fromisoformat(s_iso)
    for r in a["rows"]:
        vals = [v for v in (r["min"], r["max"], r["limit"], r["wavg"]) if v is not None]
        if not vals or max(vals) <= 20 or r["coupon"] is None:
            continue
        mat = desk.fr_date(r["maturity"])
        an, why = desk.line_analysis(s, mat, r["coupon"], reg, fs)
        if an is None:
            continue
        tf = r["coupon"] / 100
        for px in (r["min"], r["max"], r["limit"], r["wavg"]):
            if px is None:
                continue
            full = px + desk.accrued(an, tf)
            cases.append({"val": s_iso, "mat": mat.isoformat(), "em": an["em"].isoformat(), "c1": an["c1"].isoformat(),
                          "tf": tf, "y": desk.implied_yield(an, tf, full), "target": full, "f": an["f"], "A": an["A"]})
res = node("""
for(const c of payload.cases){
  const q={N:100, tf:c.tf, em:api.prParseISO(c.em), mat:api.prParseISO(c.mat), c1:api.prParseISO(c.c1), val:api.prParseISO(c.val)};
  const an=api.prAnalyze(q);
  if(an.err && an.err.length){ out.push({err:an.err}); continue; }
  out.push({f:an.f, A:an.A, P:api.prPrice(q,an,c.y).P});
}""", {"cases": cases})
worst, forms = 0, {}
for c, r in zip(cases, res):
    if "f" not in r:
        check(False, f"prAnalyze refuse le cas {c} : {r}")
        continue
    check(r["f"] == c["f"] and r["A"] == c["A"], f"formule/A differents python {c['f']}/{c['A']} js {r['f']}/{r['A']} : {c}")
    worst = max(worst, abs(r["P"] - c["target"]))
    forms[r["f"]] = forms.get(r["f"], 0) + 1
check(worst < 1e-8, f"prix -> taux : ecart max {worst}")
print(f"   {len(cases)} prix verifies (formules {forms}), ecart max {worst:.2e} pour 100 de nominal")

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
NA = {}
for s_iso, a in sorted(auctions.items()):
    M = desk.auction_metrics(s_iso, a, curves, reg, fs)
    tb = a["total"]
    check(tb is not None and abs(M["bids"] - (tb["bids"] or 0)) < 0.005 and abs(M["allotted"] - (tb["allotted"] or 0)) < 0.005,
          f"{s_iso} : totaux {M['bids']}/{M['allotted']} vs BAM {tb}")
    for r in M["rows"]:
        if r["allotted"] and r["y_wavg"] is None:
            NA[r["na"]] = NA.get(r["na"], 0) + 1
        if r["allotted"] and r["y_wavg"] is not None:
            check(r["cover"] >= 1 - 1e-12, f"{s_iso} {r['tenor']} couverture < 1")
            check(r["tail_bp"] >= -1e-6, f"{s_iso} {r['tenor']} queue negative {r['tail_bp']}")
            if r["quote"] == "price":
                check(r["limit"] <= r["wavg"] + 1e-12, f"{s_iso} {r['tenor']} prix limite > prix moyen")
            else:
                check(r["limit"] >= r["wavg"] - 1e-12, f"{s_iso} {r['tenor']} taux limite < taux moyen")
            if r["spread_bp"] is not None:
                check(abs(r["spread_bp"]) < 60, f"{s_iso} {r['tenor']} ecart a la courbe suspect {r['spread_bp']:.1f} pb")
print(f"   {len(auctions)} adjudications controlees ; lignes servies sans taux calcule (parametre officiel manquant) : {NA or 'aucune'}")

# ------------------------------------------------------------------ 6. coherence BAM
print("6. ligne 11/10/2032 : taux implicite d'adjudication vs taux de reference BAM")
an, _ = desk.line_analysis(date(2026, 11, 16), date(2032, 10, 11), 2.90, reg, fs)
y = desk.implied_yield(an, 0.029, 97.93 + desk.accrued(an, 0.029)) * 100
check(an["f"] == "4.3" and an["A"] == 366, f"11/10/2032 : formule {an['f']}, A {an['A']} (attendu 4.3, 366)")
ref = [p["taux"] for p in curves.get("2026-11-27", []) if p["echeance"] == "11/10/2032"]
if ref:
    check(abs(y - ref[0]) < 3, f"11/10/2032 : implicite {y:.3f} vs BAM {ref[0]}")
    print(f"   formule {an['f']}, A = {an['A']} : implicite {y:.3f} % vs reference BAM {ref[0]:.3f} % (27/11/2026)")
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

# ------------------------------------------------------------------ 8. DTFE : resultats, seances, E-Bond, placements
print("8. DTFE : concordance avec BAM, coupons courus, calendrier des coupons, cotations")
import dtfe  # noqa: E402
dc = dtfe.load_cache()
n_ok = 0
for st, res in sorted((dc.get("results") or {}).items()):
    if st > max(auctions):
        continue                      # la DTFE publie le jour de la seance, BAM seulement a la date de reglement
    a = auctions.get(st)
    check(a is not None, f"resultat DTFE {st} sans adjudication BAM au meme reglement")
    if not a:
        continue
    for r in res["rows"]:
        if not r["allotted"]:
            continue
        mat = date.fromisoformat(r["maturity"]).strftime("%d/%m/%Y")
        b = [x for x in a["rows"] if x["maturity"] == mat and x["allotted"]]
        check(len(b) == 1, f"{st} {mat} : ligne servie DTFE absente cote BAM")
        if len(b) != 1:
            continue
        b = b[0]
        same = abs(b["allotted"] - r["allotted"]) < 0.05 and (
            abs(b["wavg"] - r["pmp"]) < 0.005 if r["pmp"] is not None else abs(b["wavg"] - r["tmp"]) < 0.0005)
        check(same, f"{st} {mat} : BAM {b['allotted']} a {b['wavg']} / DTFE {r['allotted']} a {r['pmp'] or r['tmp']}")
        n_ok += same
check(n_ok >= 30, f"seulement {n_ok} lignes DTFE/BAM comparees")
print(f"   {n_ok} lignes servies : montant et prix moyen identiques entre la DTFE et BAM")

n_cc = n_fc = 0
for sea in (dc.get("seances") or {}).values():
    s_ = date.fromisoformat(sea["settle"])
    for ln in sea["lines"]:
        em, mat = date.fromisoformat(ln["jouissance"]), date.fromisoformat(ln["maturity"])
        c1 = desk.first_coupon(em, mat)
        if ln["first_coupon"] > ln["jouissance"]:            # le champ est parfois une coquille (date anterieure)
            check(c1.isoformat() == ln["first_coupon"], f"{ln['isin']} : 1er coupon {c1} vs DTFE {ln['first_coupon']}")
            n_fc += 1
        an = desk.analyze(em, mat, s_, c1)
        if an["Mi"] > 365:
            cc = round(desk.accrued(an, ln["coupon"] / 100) * 1000, 2)
        else:                                               # lignes a un an ou moins : base 360
            cc = round(ln["coupon"] * (s_ - em).days / 360 * 1000, 2)
        check(abs(cc - ln["cc"]) < 0.005, f"{ln['isin']} au {s_} : coupon couru {cc} vs DTFE {ln['cc']}")
        n_cc += 1
print(f"   {n_cc} coupons courus des communiques de seance reproduits au centime ; {n_fc} dates de 1er coupon conformes")

eb = dc.get("ebond") or {}
bad = [(d, r["isin"]) for d, v in eb.items() for r in v["rows"] if r["sell"] is not None and r["buy"] is not None and r["sell"] > r["buy"]]
check(not bad, f"E-Bond : taux de vente > taux d'achat {bad[:3]}")
pl = list((dc.get("placements") or {}).values())
check(all(x["amount"] > 0 and 0 < x["rate"] < 10 for x in pl), "placements : montant ou taux hors bornes")
print(f"   {len(eb)} jours de cotations E-Bond, {len(pl)} placements du Tresor controles")

# ------------------------------------------------------------------ 9. portage : duration modifiee
print("9. duration modifiee vs derivee numerique du prix")
worst = 0.0
for mat, cpn, y in ((date(2035, 6, 18), 3.55, 0.0358), (date(2055, 4, 19), 4.50, 0.0459), (date(2028, 2, 14), 2.30, 0.0248)):
    s_ = date(2026, 12, 1)
    ds = desk.coupon_dates(s_, mat)
    def pv(yy):
        return sum((cpn + (100 if d == mat else 0)) / (1 + yy) ** ((d - s_).days / 365) for d in ds)
    num = -(pv(y + 1e-6) - pv(y - 1e-6)) / 2e-6 / pv(y)
    worst = max(worst, abs(num - desk.mod_duration(s_, mat, cpn, y)))
check(worst < 1e-5, f"duration modifiee : ecart {worst}")
print(f"   ecart max {worst:.1e} an")

# ------------------------------------------------------------------ 10. series BAM automatiques
print("10. series BAM : decisions ajoutees automatiquement, sans doublon")
import bam_series as bs  # noqa: E402
base = [("2026-06-23", 2.25), ("2026-09-22", 2.25)]
cache = {"meetings": ["2026-09-22", "2026-12-15"], "policy": {"2026-12-16": 2.25, "2026-12-18": 2.0, "2026-12-21": 2.0}}
check(bs.merge_decisions(base, cache, today=date(2026, 12, 16)) == base, "decision ajoutee avant d'etre effective")
m = bs.merge_decisions(base, cache, today=date(2026, 12, 21))
check(m == base + [("2026-12-15", 2.0)], f"decision du 15/12 simulee : {m}")
cache["history"] = {"2026-09-24": 2.25, "2026-12-17": 2.0}
m = bs.merge_decisions(base, cache, today=date(2027, 1, 20))
check(m == base + [("2026-12-17", 2.0)], f"table officielle : doublon ou oubli : {m}")
real = bs.decisions()
check(all(abs((date.fromisoformat(b[0]) - date.fromisoformat(a[0])).days) > 4 for a, b in zip(real, real[1:])), "decisions en double")
sc = bs.load()
check(all(0 < v[0] < 10 for v in sc.get("monia", {}).values()) and len(sc.get("monia", {})) > 900, "MONIA automatique")
check(len(sc.get("inflation", {})) > 100, "inflation automatique")
print(f"   {len(real)} decisions, {len(sc.get('monia', {}))} seances MONIA, {len(sc.get('inflation', {}))} mois d'inflation")

print()
if FAIL:
    print(f"{len(FAIL)} ECHEC(S)")
    sys.exit(1)
print("TOUS LES TESTS PASSENT")
