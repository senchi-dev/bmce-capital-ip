"""Desk taux MAD : courbe BAM (historique, ajustement Nelson-Siegel, rich/cheap), adjudications du Tresor,
note du matin. Tout est calcule ici, au build ; le JS ne fait qu'afficher.

Sources primaires uniquement :
  - Courbe de reference des bons du Tresor, BAM (page publique, un tableau par jour ouvre).
  - Resultats des emissions de bons du Tresor, BAM (un tableau par date de reglement).
  - Indice MONIA, BAM (page publique).
  - FRED (taux US, EUR/USD, Brent, taux de depot BCE).
  - DTFE, communiques PDF (dtfe.py) : TMP officiel des adjudications, communiques de seance, cotations E-Bond,
    besoin mensuel du Tresor, placements des excedents de tresorerie.

Conventions (identiques au pricer, pricer.js / annexe II.2.N de la circulaire AMMC) :
  - point de courbe : maturite m = echeance - date de valeur publiee ; <= 365 j : taux monetaire (base 360),
    > 365 j : taux actuariel (base 365) ;
  - interpolation lineaire, extrapolation lineaire au-dela du dernier point, plate avant le premier point,
    conversion monetaire/actuariel quand l'interpolation franchit un an, arrondi a 3 decimales (en %).
"""
import calendar
import html as _html
import json
import math
import os
import re
import time
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import requests

import bam_series as _bam
import dtfe as _dtfe

ROOT = Path(__file__).resolve().parent
CACHE = ROOT / "data" / "desk_cache.json"
UA = {"User-Agent": "Mozilla/5.0"}
BKAM = "https://www.bkam.ma/fr/Marches/Principaux-indicateurs/"
REF_URL = BKAM + "Marche-obligataire/Marche-des-bons-de-tresor/Marche-secondaire/Taux-de-reference-des-bons-du-tresor"
REF_BLOCK = "e1d6b9bbf87f86f8ba53e8518e882982"
ADJ_URL = (BKAM + "Marche-obligataire/Marche-des-bons-de-tresor/Marche-des-adjudications-des-bons-du-tresor/"
           "Resultats-des-emissions-de-bons-du-tresor")
ADJ_BLOCK = "f8d362b3c0ed59471cdd44431682a04a"
MONIA_URL = BKAM + "Marche-monetaire/Indice-monia-moroccan-overnight-index-average"

CURVE_WINDOW_DAYS = 190        # ~6 mois calendaires d'historique de courbe
AUCTION_DISPLAY_DAYS = 182     # ~26 semaines d'adjudications affichees
AUCTION_ARCHIVE_START = date(2023, 6, 1)   # archive complete : sert a dater la premiere apparition de chaque ligne
REFRESH_DAYS = 7               # dates recentes re-interrogees a chaque build (publication tardive)
Z_MIN_OBS = 20                 # nombre minimal d'observations pour un z-score

# Calendrier 2026 des reunions du Conseil de BAM : communique du 16 decembre 2025, point 17.
BAM_MEETINGS = ["2026-03-17", "2026-06-23", "2026-09-22", "2026-12-15"]

TENORS = [("13w", 91, "13 sem.", "13w"), ("26w", 182, "26 sem.", "26w"), ("52w", 364, "52 sem.", "52w"),
          ("2y", 2, "2 ans", "2y"), ("5y", 5, "5 ans", "5y"), ("10y", 10, "10 ans", "10y"),
          ("15y", 15, "15 ans", "15y"), ("20y", 20, "20 ans", "20y")]


# ---------------------------------------------------------------- dates et nombres
def add_years(d, k):
    y = d.year + k
    return date(y, d.month, min(d.day, calendar.monthrange(y, d.month)[1]))


def fr_date(s):
    d, m, y = (int(x) for x in s.split("/"))
    return date(y, m, d)


def parse_num(s):
    """'1 690,00' -> 1690.0 ; '2,25 %' -> 2.25 ; '-' ou '' -> None."""
    s = (s or "").replace("\xa0", " ").replace("%", "").replace(" ", "").strip()
    if s in ("", "-"):
        return None
    return float(s.replace(",", "."))


def _rows(table_html):
    out = []
    for row in re.findall(r"<tr[^>]*>(.*?)</tr>", table_html, re.S):
        cells = [_html.unescape(re.sub(r"<[^>]+>", "", c)).replace("\xa0", " ").strip()
                 for c in re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", row, re.S)]
        if cells:
            out.append(cells)
    return out


_BKAM_DOWN = False   # disjoncteur : bkam.ma bloque les serveurs GitHub ; apres un echec complet, on n'insiste plus


def _get(url, params):
    global _BKAM_DOWN
    if _BKAM_DOWN:
        return None
    for k in range(3):
        try:
            r = requests.get(url, params=params, headers=UA, timeout=25)
            r.raise_for_status()
            return r.text
        except Exception:
            time.sleep(1.5 * (k + 1))
    _BKAM_DOWN = True
    return None


# ---------------------------------------------------------------- fetchers BAM
def parse_ref_curve(page):
    """Tableau 'Taux de reference des bons du Tresor'. None si pas de tableau (week-end, ferie)."""
    m = re.search(r"<table[^>]*dynamic_contents_ref_12.*?</table>", page, re.S)
    if not m:
        return None
    pts = []
    for c in _rows(m.group(0)):
        if len(c) < 4 or c[0] in ("Total", "Date d'échéance"):
            continue
        taux = parse_num(c[2])
        if taux is None or not re.match(r"\d{2}/\d{2}/\d{4}$", c[0]) or not re.match(r"\d{2}/\d{2}/\d{4}$", c[3]):
            continue
        pts.append({"echeance": c[0], "taux": taux, "date_valeur": c[3]})
    return pts or None


def _checked_page(url, block, d):
    """Page BAM pour la date d. Leve RuntimeError si la page n'est pas la bonne : un tableau absent ne veut dire
    « pas de donnee ce jour » que si le formulaire de la page affiche bien la date demandee (sinon page d'erreur
    ou de limitation renvoyee en HTTP 200, constate le 10/08/2026 sur les adjudications)."""
    ds = d.strftime("%d/%m/%Y")
    page = _get(url, {"date": ds, "block": block})
    if page is None:
        raise RuntimeError("BAM injoignable")
    m = re.search(r"name='date'[^>]*value=\"([^\"]*)\"", page)
    if not m or m.group(1) != ds:
        raise RuntimeError(f"page BAM inattendue pour {ds}")
    return page


def fetch_ref_curve(d):
    return parse_ref_curve(_checked_page(REF_URL, REF_BLOCK, d))


def parse_auction(page):
    """Tableau 'Resultats des emissions de bons du Tresor' (montants en MDH). None si pas de reglement ce jour."""
    m = re.search(r"<table[^>]*dynamic_contents_ref_7.*?</table>", page, re.S)
    if not m:
        return None
    rows, total = [], None
    for c in _rows(m.group(0)):
        if len(c) < 8 or c[0] == "Maturités":
            continue
        if c[0] == "Total":
            total = {"bids": parse_num(c[2]), "allotted": parse_num(c[5])}
            continue
        mat, _, cpn = c[1].partition(",")
        rows.append({"tenor": c[0], "maturity": mat.strip(),
                     "coupon": float(cpn.replace("%", "").strip()) if cpn.strip() else None,
                     "bids": parse_num(c[2]), "min": parse_num(c[3]), "max": parse_num(c[4]),
                     "allotted": parse_num(c[5]), "limit": parse_num(c[6]), "wavg": parse_num(c[7])})
    if not rows:
        return None
    return {"rows": rows, "total": total}


def fetch_auction(d):
    return parse_auction(_checked_page(ADJ_URL, ADJ_BLOCK, d))


# ---------------------------------------------------------------- API officielle BAM (adjudications)
API_ADJU = "https://api.centralbankofmorocco.ma/adju/Version1/api/TELADJAdjuNormal"
API_PAUSE = 13          # quota du portail : 5 appels par minute
_api_last = [0.0]


def bam_api_key():
    k = os.environ.get("BAM_API_KEY_ADJU")
    if k:
        return k
    try:
        from config_api_bam import API_KEY_ADJU   # dev local uniquement (fichier ignore par git)
        return API_KEY_ADJU
    except Exception:
        return None


def parse_auction_api(data):
    """Reponse JSON de TELADJAdjuNormal -> meme structure que parse_auction. L'API ecrit 0 la ou la page
    affiche « - » (montant non adjuge, pas de soumission) : on remet None. Lignes triees par echeance,
    comme la page. Total = somme des lignes (la page BAM l'affiche, l'API non)."""
    if not data:
        return None
    rows = []
    for r in data:
        mat, _, cpn = r["caracteristique"].partition(",")
        allotted = r["mntAdjuge"] or None
        bids = r["mntPropose"] or None
        rows.append({"tenor": r["maturite"], "maturity": mat.strip(),
                     "coupon": float(cpn.replace("%", "").strip()) if cpn.strip() else None,
                     "bids": bids, "min": r["tauxPrixMin"] if bids else None, "max": r["tauxPrixMax"] if bids else None,
                     "allotted": allotted,
                     "limit": r["tauxPrixlimite"] if allotted else None,
                     "wavg": r["tauxPrixMoyenPondere"] if allotted else None})
    # L'API renvoie parfois chaque ligne deux fois (02/01/2024, 26/02/2024) : doublons stricts retires.
    uniq = []
    for x in rows:
        if x not in uniq:
            uniq.append(x)
    rows = sorted(uniq, key=lambda x: fr_date(x["maturity"]))
    return {"rows": rows, "total": {"bids": sum(x["bids"] or 0 for x in rows) or None,
                                    "allotted": sum(x["allotted"] or 0 for x in rows) or None}}


def fetch_auction_api(d, key=None):
    key = key or bam_api_key()
    if not key:
        raise RuntimeError("cle API BAM absente")
    for k in range(6):
        wait = API_PAUSE - (time.time() - _api_last[0])
        if wait > 0:
            time.sleep(wait)
        _api_last[0] = time.time()
        try:
            r = requests.get(API_ADJU, params={"dateReglement": d.isoformat()},
                             headers={"Ocp-Apim-Subscription-Key": key}, timeout=40)
        except Exception:
            continue
        if r.status_code == 429:
            m = re.search(r"(\d+)\s*seconds", r.text)
            time.sleep(int(m.group(1)) + 2 if m else 30)
            continue
        if r.status_code == 204:
            return None
        if r.status_code != 200:
            raise RuntimeError(f"API BAM : HTTP {r.status_code}")
        return parse_auction_api(r.json())
    raise RuntimeError("API BAM injoignable")


API_DIFF_LOG = ROOT / "data" / "api_vs_page.log"


def sync_auctions(today, log=print):
    """Adjudications depuis AUCTION_ARCHIVE_START. Source de reference : la page publique de BAM (avec sa ligne
    Total). L'API officielle n'est utilisee que si la page est injoignable (serveurs GitHub) et uniquement pour
    les reglements manquants ; ces entrees sont marquees src='api' et remplacees par la page au prochain passage
    du Mac, tout ecart etant journalise dans data/api_vs_page.log."""
    cache = _load_cache()
    store = cache.setdefault("auction", {})
    key = bam_api_key()
    n_req = 0
    d = AUCTION_ARCHIVE_START
    while d <= today:
        iso = d.isoformat()
        cur = store.get(iso, "absent")
        recent = (today - d).days <= REFRESH_DAYS
        from_api = isinstance(cur, dict) and cur.get("src") == "api"
        if d.weekday() < 5 and (cur == "absent" or (recent and cur is None) or (from_api and not _BKAM_DOWN)):
            v = src = None
            if not _BKAM_DOWN:
                try:
                    v, src = fetch_auction(d), "page"
                    n_req += 1
                except RuntimeError:
                    pass
            if src is None and key and not from_api:
                try:
                    v, src = fetch_auction_api(d, key), "api"
                    n_req += 1
                except RuntimeError:
                    pass
            if src == "api" and v is None:
                src = None   # l'API est lacunaire (64 reglements reels absents sur 2025-2026) : seul la page peut dire « pas d'adjudication »
            if src is not None:
                if v is not None:
                    v["src"] = src
                if from_api and src == "page":
                    a = {k: cur[k] for k in ("rows", "total")}
                    b = {k: v[k] for k in ("rows", "total")} if v else None
                    if a != b:
                        with open(API_DIFF_LOG, "a", encoding="utf-8") as fh:
                            fh.write(f"{today.isoformat()} reglement {iso} : API {json.dumps(a, ensure_ascii=False)} | page {json.dumps(b, ensure_ascii=False)}\n")
                        log(f"ATTENTION : adjudication {iso}, l'API differait de la page BAM (page retenue)")
                store[iso] = v
        d += timedelta(days=1)
    CACHE.write_text(json.dumps(cache, ensure_ascii=False, indent=0, sort_keys=True), encoding="utf-8")
    return {k: v for k, v in store.items() if v is not None}, n_req


def parse_monia(page):
    m = re.search(r"<table[^>]*dynamic_contents.*?</table>", page, re.S)
    if not m:
        return []
    out = []
    for c in _rows(m.group(0)):
        if len(c) < 4 or not re.match(r"\d{2}/\d{2}/\d{4}$", c[2]):
            continue
        v = parse_num(c[0])
        if v is None:
            continue
        out.append({"date": fr_date(c[2]).isoformat(), "published": fr_date(c[3]).isoformat(),
                    "monia": v, "volume": parse_num(c[1])})
    return sorted(out, key=lambda x: x["date"])


def fetch_monia():
    page = _get(MONIA_URL, {})
    return parse_monia(page) if page else []


def sync_monia():
    """Fusionne les 10 dernieres seances publiees dans le cache (garde ~60 seances). Renvoie l'historique en cache."""
    cache = _load_cache()
    store = {r["date"]: r for r in cache.get("monia", [])}
    for r in fetch_monia():
        store[r["date"]] = r
    hist = [store[k] for k in sorted(store)][-60:]
    cache["monia"] = hist
    CACHE.write_text(json.dumps(cache, ensure_ascii=False, indent=0, sort_keys=True), encoding="utf-8")
    return hist


def sync_bam(today=None, log=print):
    """Rafraichit toutes les donnees BAM du desk (a lancer depuis une machine qui atteint bkam.ma).
    Met aussi a jour data/courbe_bam_latest.json, la courbe du pricer, au meme format que build.load_courbe_bam."""
    today = today or date.today()
    curves, n1 = _sync("curve", fetch_ref_curve, CURVE_WINDOW_DAYS, today)
    auctions, n2 = sync_auctions(today, log)
    monia = sync_monia()
    if curves:
        last = max(curves)
        (ROOT / "data" / "courbe_bam_latest.json").write_text(
            json.dumps({"date": last, "points": curves[last]}, ensure_ascii=False, indent=1), encoding="utf-8")
    log(f"BAM : {len(curves)} courbes ({n1} req.), {len(auctions)} adjudications ({n2} req.), "
        f"MONIA {len(monia)} seances, bkam {'injoignable' if _BKAM_DOWN else 'OK'}")
    return not _BKAM_DOWN


# ---------------------------------------------------------------- cache incremental
def _load_cache():
    if CACHE.exists():
        return json.loads(CACHE.read_text(encoding="utf-8"))
    return {"curve": {}, "auction": {}}


def _sync(kind, fetch, window_days, today, weekdays_only=True):
    cache = _load_cache()
    store = cache.setdefault(kind, {})
    start = today - timedelta(days=window_days)
    d, n_req = start, 0
    while d <= today:
        iso = d.isoformat()
        recent = (today - d).days <= REFRESH_DAYS
        if (not weekdays_only or d.weekday() < 5) and (iso not in store or (recent and store[iso] is None)):
            try:
                store[iso] = fetch(d)
                n_req += 1
            except RuntimeError:
                pass        # on garde l'etat precedent, on reessaiera au prochain build
        d += timedelta(days=1)
    for iso in [k for k in store if k < start.isoformat()]:
        del store[iso]
    CACHE.write_text(json.dumps(cache, ensure_ascii=False, indent=0, sort_keys=True), encoding="utf-8")
    return {k: v for k, v in store.items() if v is not None}, n_req


# ---------------------------------------------------------------- conventions (miroir de pricer.js)
def to_act(rm, m):
    return (1 + rm * m / 360) ** (365 / m) - 1


def to_mon(ra, m):
    return ((1 + ra) ** (m / 365) - 1) * 360 / m


def curve_points(points):
    """[(m, r, echeance)] tries par m ; r en fraction ; m = echeance - date de valeur (jours)."""
    P = []
    for p in points:
        m = (fr_date(p["echeance"]) - fr_date(p["date_valeur"])).days
        if m > 0:
            P.append((m, p["taux"] / 100, p["echeance"]))
    return sorted(P)


def curve_rate(P, m):
    """Identique a prCurveRate (pricer.js). Retourne le taux (fraction) arrondi a 1e-5, ou None."""
    if len(P) < 2:
        return None
    if m <= P[0][0]:
        return _round5(P[0][1])
    i = next((k for k, p in enumerate(P) if p[0] >= m), -1)
    a, b = (P[-2], P[-1]) if i < 0 else (P[i - 1], P[i])
    ra, rb = a[1], b[1]
    if m <= 365 and b[0] > 365:
        rb = to_mon(b[1], b[0])
    elif m > 365 and a[0] <= 365:
        ra = to_act(a[1], a[0])
    return _round5(ra + (rb - ra) * (m - a[0]) / (b[0] - a[0]))


def _round5(x):
    """Math.round(x*1e5)/1e5 du JS (arrondi au plus proche, egalite vers +inf), pas l'arrondi bancaire de Python."""
    return math.floor(x * 1e5 + 0.5) / 1e5


def tenor_days(d, n):
    """13/26/52 semaines : 91/182/364 jours ; n ans : jours jusqu'au meme quantieme n annees plus tard."""
    return n if n > 30 else (add_years(d, n) - d).days


# ---------------------------------------------------------------- Nelson-Siegel
def ns_basis(t, tau):
    x = t / tau
    f1 = (1 - np.exp(-x)) / x
    return np.column_stack([np.ones_like(t), f1, f1 - np.exp(-x)])


# tau borne a 10 ans : meme qualite d'ajustement qu'avec 30 ans sur l'historique (RMSE moyen 4,98 vs 4,91 pb)
# mais niveau de long terme beta0 economiquement coherent (4,4 a 5,2 %, contre -7 a +5 % sans borne).
TAUS = np.exp(np.linspace(np.log(0.1), np.log(10.0), 600))


def ns_fit(t, y):
    """Moindres carres : tau sur une grille (0,1 a 10 ans), betas par MCO. t en annees, y en %."""
    best = None
    for tau in TAUS:
        X = ns_basis(t, tau)
        beta, *_ = np.linalg.lstsq(X, y, rcond=None)
        sse = float(np.sum((X @ beta - y) ** 2))
        if best is None or sse < best[0]:
            best = (sse, tau, beta)
    sse, tau, beta = best
    return {"tau": float(tau), "beta": [float(b) for b in beta],
            "rmse_bp": math.sqrt(sse / len(t)) * 100}


def ns_eval(fit, t):
    return ns_basis(np.atleast_1d(np.asarray(t, dtype=float)), fit["tau"]) @ np.array(fit["beta"])


def fit_day(points):
    """Ajuste un jour de courbe. Tous les points sont ramenes en taux actuariel (base 365) avant l'ajustement."""
    P = curve_points(points)
    t = np.array([m / 365 for m, _, _ in P])
    y = np.array([(r if m > 365 else to_act(r, m)) * 100 for m, r, _ in P])
    fit = ns_fit(t, y)
    fitted = ns_eval(fit, t)
    lines = [{"echeance": e, "m": m, "years": m / 365, "bam": r * 100, "act": float(ya), "fit": float(yf),
              "resid_bp": float((ya - yf) * 100)} for (m, r, e), ya, yf in zip(P, y, fitted)]
    return fit, lines


# ---------------------------------------------------------------- prix -> taux (annexe II.2.N, miroir de pricer.js)
def has29(a, b):
    """Un 29 fevrier dans [a, b[ ?"""
    for y in range(a.year, b.year + 1):
        if calendar.isleap(y) and a <= date(y, 2, 29) < b:
            return True
    return False


def first_coupon(em, mat):
    """Premier coupon : premier anniversaire de l'echeance >= emission + 1 an (premier coupon long si > 1 an).
    Regle verifiee sur les communiques du Tresor (coupons courus publies, voir tests)."""
    lim, d1 = add_years(em, 1), mat
    while add_years(d1, -1) >= lim:
        d1 = add_years(d1, -1)
    return d1


def analyze(em, mat, val, c1=None):
    """Miroir de prAnalyze : formule de l'annexe et parametres. Dates : objets date."""
    c1 = c1 or min(add_years(em, 1), mat)
    Mi, Mr = (mat - em).days, (mat - val).days
    post = c1 > add_years(em, 1)
    dates, d = [], c1
    while d < mat:
        dates.append(d)
        d = add_years(d, 1)
    dates.append(mat)
    single = len(dates) == 1
    up = [x for x in dates if x > val]
    n = len(up)
    nj = (up[0] - val).days if n else 0
    nxt = up[0] if n else mat
    prev = em if nxt == dates[0] else add_years(nxt, -1)
    A = 366 if has29(prev, nxt) else 365
    if Mi <= 365:
        f = "1"
    elif Mr <= 365:
        f = "3" if (post and single) else "2"
    else:
        f = "4.2" if (post and single) else ("4.3" if (post and val < c1) else "4.1")
    return {"em": em, "mat": mat, "val": val, "c1": c1, "Mi": Mi, "Mr": Mr, "post": post, "up": up, "n": n,
            "nj": nj, "A": A, "f": f, "prev": prev, "nxt": nxt}


def price(an, tf, tr):
    """Miroir de prPrice, pour 100 de nominal (tf, tr en fraction)."""
    f, A, Mi, Mr, nj, n = an["f"], an["A"], an["Mi"], an["Mr"], an["nj"], an["n"]
    if f == "1":
        return 100 * (1 + tf * Mi / 360) / (1 + tr * Mr / 360)
    if f == "2":
        return 100 * (1 + tf) / (1 + tr * Mr / 360)
    if f == "3":
        return 100 * (1 + tf * Mi / A) / (1 + tr * Mr / 360)
    if f == "4.2":
        return 100 * (1 + tf * Mi / A) / (1 + tr) ** (nj / A)
    P = 0.0
    for i in range(1, n + 1):
        c = 100 * tf
        if f == "4.3" and i == 1:
            c = 100 * tf * (an["c1"] - an["em"]).days / A
        if i == n:
            c += 100
        P += c / (1 + tr) ** (nj / A + i - 1)
    return P


def accrued(an, tf):
    """Coupon couru pour 100 : tf x jours depuis le debut de la periode (emission ou coupon precedent) / A,
    A = 366 si la periode de coupon en cours contient un 29 fevrier. Reproduit au centime les coupons courus
    des communiques du Tresor (lignes de maturite initiale > 1 an)."""
    return 100 * tf * (an["val"] - an["prev"]).days / an["A"]


def implied_yield(an, tf, full):
    lo, hi = -0.05, 0.5
    for _ in range(200):
        mid = (lo + hi) / 2
        if price(an, tf, mid) > full:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


# ---------------------------------------------------------------- registre des lignes (communiques du Tresor)
COMMUNIQUES = ROOT / "data" / "tresor_communiques.json"


def load_registry(auctions_all, dc=None):
    """Date d'emission officielle par ligne (echeance|coupon), tiree des communiques d'emission du Tresor :
    - ligne citee avec un code ISIN : date d'emission du communique (tous les communiques doivent concorder) ;
    - nouvelle ligne proposee (sans ISIN) : emise a cette date seulement si BAM publie un montant adjuge ce jour-la
      (sinon la ligne n'a pas ete creee : cas du 14/02/2028 propose le 27/07/2026, emis le 10/08/2026)."""
    if not COMMUNIQUES.exists():
        return {}
    reg, proposals = {}, []
    for n in json.loads(COMMUNIQUES.read_text(encoding="utf-8"))["notices"]:
        for r in n["rows"]:
            if r["coupon"] is None:
                continue
            key = f"{r['maturity']}|{r['coupon']:.2f}"
            if r["isin"]:
                em = fr_date(r["emission"])
                if key in reg and reg[key]["em"] != em:
                    raise ValueError(f"communiques en desaccord sur la date d'emission de {key}")
                reg[key] = {"em": em, "isin": r["isin"], "src": "isin"}
            else:
                proposals.append((key, n["settle"]))
    for sea in sorted(((dc or {}).get("seances") or {}).values(), key=lambda x: x["seance"]):
        for ln in sea["lines"]:
            key = f"{date.fromisoformat(ln['maturity']).strftime('%d/%m/%Y')}|{ln['coupon']:.2f}"
            em = date.fromisoformat(ln["jouissance"])
            if key in reg and reg[key]["em"] != em:
                raise ValueError(f"communique DTFE en desaccord sur la date d'emission de {key}")
            reg[key] = {"em": em, "isin": ln["isin"], "src": "isin"}
        for ln in sea["new"]:
            proposals.append((f"{date.fromisoformat(ln['maturity']).strftime('%d/%m/%Y')}|{ln['coupon']:.2f}", sea["settle"]))
    for key, settle in proposals:
        if key in reg:
            continue
        a = auctions_all.get(settle)
        if a and any(f"{r['maturity']}|{(r['coupon'] or 0):.2f}" == key and r["allotted"] for r in a["rows"]):
            reg[key] = {"em": date.fromisoformat(settle), "isin": None, "src": "first"}
    return reg


def first_seen(auctions_all, curves):
    """Premiere adjudication ou la ligne est servie. Une ligne n'est servie qu'une fois creee, donc emission <= cette
    date (une simple proposition non servie ne compte pas : le 14/02/2028 est propose le 27/07/2026, emis le 10/08)."""
    fs = {}
    for iso in sorted(auctions_all):
        for r in auctions_all[iso]["rows"]:
            if r["coupon"] is not None and r["allotted"]:
                fs.setdefault(f"{r['maturity']}|{r['coupon']:.2f}", date.fromisoformat(iso))
    return fs


def line_analysis(settle, mat, cpn, reg, fs):
    """Analyse exacte d'une ligne cotee en prix, ou (None, raison) si un parametre manque.
    Ligne au registre : emission officielle. Sinon, si la ligne existait deja 2 ans avant le reglement, son premier
    coupon (< emission + 2 ans) est forcement passe et le calendrier est standard. Sinon : non calcule."""
    key = f"{mat.strftime('%d/%m/%Y')}|{cpn:.2f}"
    if key in reg:
        em = reg[key]["em"]
        if settle < em:
            return None, "pas_emise"
        an = analyze(em, mat, settle, first_coupon(em, mat))
        how = "registre"
    elif key in fs and settle >= add_years(fs[key], 2):
        nxt = coupon_dates(settle, mat)[0]
        an = analyze(add_years(nxt, -2), mat, settle)
        how = "standard"
    else:
        return None, "emission"
    if an["Mi"] <= 365 and settle != an["em"]:
        return None, "court"         # convention de coupon couru non verifiee pour ces lignes
    return dict(an, how=how), None


def coupon_dates(settle, maturity):
    ds = [maturity]
    while add_years(ds[-1], -1) > settle:
        ds.append(add_years(ds[-1], -1))
    return sorted(ds)


# ---------------------------------------------------------------- adjudications
def official_row(off, r):
    """Ligne du resultat DTFE correspondant a une ligne BAM (meme echeance et coupon), si les deux sources concordent
    (montant retenu et prix moyen identiques). Sinon None : on n'affiche pas un TMP qu'on ne peut pas rattacher."""
    if not off or not r["allotted"] or r["coupon"] is None:
        return None
    mat = fr_date(r["maturity"]).isoformat()
    c = [x for x in off["rows"] if x["maturity"] == mat and abs((x["coupon"] or 0) - r["coupon"]) < 1e-9 and x["allotted"]]
    if len(c) != 1:
        return None
    x = c[0]
    if abs(x["allotted"] - r["allotted"]) > 0.05:
        return None
    if x["pmp"] is not None and (r["wavg"] is None or abs(x["pmp"] - r["wavg"]) > 0.005):
        return None
    return x


def auction_metrics(settle_iso, auc, curves, reg, fs, off=None):
    settle = date.fromisoformat(settle_iso)
    prev = sorted(k for k in curves if k < settle_iso)
    ref_date = prev[-1] if prev else None
    P = curve_points(curves[ref_date]) if ref_date else []
    out = []
    for r in auc["rows"]:
        mat = fr_date(r["maturity"])
        m = (mat - settle).days
        vals = [v for v in (r["min"], r["max"], r["limit"], r["wavg"]) if v is not None]
        quote = "price" if vals and max(vals) > 20 else "rate"
        row = dict(r, m=m, quote=quote, y_wavg=None, y_limit=None, tail_bp=None, curve=None, spread_bp=None,
                   cover=None, served=None, accrued=None, formula=None, emission=None, line_how=None, na=None,
                   tmp_off=None, last_tmp=None, chg_bp=None, isin=None)
        if quote == "rate" and r["allotted"] and r["wavg"] is not None:
            row["tmp_off"] = r["wavg"] / 100            # 13/26 semaines : taux publie, identique BAM et DTFE
        o = official_row(off, r)
        if o:
            row.update(tmp_off=o["tmp"] / 100, last_tmp=o["last_tmp"] / 100 if o["last_tmp"] is not None else None,
                       chg_bp=o["chg_bp"], isin=o["isin"])
        if r["allotted"]:
            row["cover"] = r["bids"] / r["allotted"]
            row["served"] = r["allotted"] / r["bids"]
        if r["allotted"] and r["wavg"] is not None:
            if quote == "rate":
                row["y_wavg"], row["y_limit"] = r["wavg"] / 100, r["limit"] / 100
            else:
                an, why = line_analysis(settle, mat, r["coupon"], reg, fs)
                if an is None:
                    row["na"] = why
                else:
                    tf = r["coupon"] / 100
                    cc = accrued(an, tf)
                    row.update(accrued=cc, formula=an["f"], line_how=an["how"],
                               emission=an["em"].isoformat() if an["how"] == "registre" else None,
                               y_wavg=implied_yield(an, tf, r["wavg"] + cc),
                               y_limit=implied_yield(an, tf, r["limit"] + cc))
            if row["y_wavg"] is not None:
                row["tail_bp"] = (row["y_limit"] - row["y_wavg"]) * 1e4
                cr = curve_rate(P, m) if P else None
                if cr is not None:
                    row["curve"] = cr
                    row["spread_bp"] = (row["y_wavg"] - cr) * 1e4
        out.append(row)
    bids = sum(r["bids"] or 0 for r in auc["rows"])
    allot = sum(r["allotted"] or 0 for r in auc["rows"])
    return {"settle": settle_iso, "curve_date": ref_date, "rows": out, "bids": bids, "allotted": allot,
            "total_bam": auc["total"], "served": (allot / bids) if bids else None, "src": auc.get("src", "page"),
            "dtfe": {"auction": off["auction"], "url": off["url"]} if off else None}


# ---------------------------------------------------------------- DTFE : seance a venir, offre, E-Bond, portage, liquidite
def _dmy(iso_d):
    return date.fromisoformat(iso_d).strftime("%d/%m/%Y")


def preauction(dc, auctions, curves):
    """Derniere seance annoncee par la DTFE, avec pour chaque ligne offerte : cotation E-Bond, niveau de la courbe BAM,
    et l'historique officiel de la ligne (dernier TMP, couverture) tire des resultats DTFE."""
    seas = sorted((dc.get("seances") or {}).values(), key=lambda x: x["seance"])
    if not seas:
        return None
    sea = seas[-1]
    res = dc.get("results") or {}
    done = next((r for r in res.values() if r["auction"] == sea["seance"]), None)
    eb_dates = sorted(dc.get("ebond") or {})
    eb = dc["ebond"][eb_dates[-1]] if eb_dates else None
    cdates = sorted(k for k in curves if curves[k])
    cdate = cdates[-1] if cdates else None
    P = curve_points(curves[cdate]) if cdate else []
    settle = date.fromisoformat(sea["settle"])

    def history(isin, mat_iso):
        h = []
        for st in sorted(res, reverse=True):
            for x in res[st]["rows"]:
                if (isin and x["isin"] == isin) or (not isin and x["maturity"] == mat_iso):
                    h.append({"auction": res[st]["auction"], "settle": st, "bids": x["bids"], "allotted": x["allotted"],
                              "tmp": x["tmp"], "tmp_bids": x["tmp_bids"], "pmp": x["pmp"]})
        return h

    def enrich(ln, isin):
        mat = date.fromisoformat(ln["maturity"])
        m = (mat - settle).days
        cr = curve_rate(P, m) if P else None
        q = next((x for x in (eb["rows"] if eb else []) if x["isin"] == isin), None) if isin else None
        h = history(isin, ln["maturity"])
        served = [x for x in h if x["allotted"]]
        return dict(ln, isin=isin, m=m, curve=cr, curve_kind="mon" if m <= 365 else "act",
                    ebond=dict(q, date=eb["date"]) if q else None, history=h[:6],
                    last_served=served[0] if served else None)
    lines = [enrich(ln, ln["isin"]) for ln in sea["lines"]] + [enrich(dict(ln, cc=None, first_coupon=None), None) for ln in sea["new"]]
    pending = None            # resultat publie par la DTFE mais pas encore par BAM (qui publie au reglement)
    if done and not auctions.get(done["settle"]):
        pending = {"settle": done["settle"], "url": done["url"], "rows": done["rows"]}
    return {"seance": sea["seance"], "settle": sea["settle"], "tenors": sea["tenors"], "url": sea["url"],
            "result_published": bool(done), "pending": pending, "curve_date": cdate, "lines": lines}


def supply(dc, auctions, today):
    """Besoin mensuel annonce par la DTFE (fourchette) et montant leve aux adjudications, par mois de reglement."""
    raised, n = {}, {}
    for st, a in auctions.items():
        if a:
            raised[st[:7]] = raised.get(st[:7], 0) + (a["total"]["allotted"] or 0)
            n[st[:7]] = n.get(st[:7], 0) + 1
    bes = dc.get("besoin") or {}
    months = sorted(set(bes) | {today.isoformat()[:7]})
    months = [m for m in months if m >= (today - timedelta(days=400)).isoformat()[:7]]
    rows = [{"month": m, "lo": bes[m]["lo"] if m in bes else None, "hi": bes[m]["hi"] if m in bes else None,
             "raised": raised.get(m, 0) / 1000, "n": n.get(m, 0), "url": bes[m]["url"] if m in bes else None}
            for m in months]
    return rows[::-1]


def ebond_view(dc, curves):
    """Dernieres cotations E-Bond, comparees a la courbe BAM du meme jour et a la cotation d'une semaine avant."""
    ds = sorted(dc.get("ebond") or {})
    if not ds:
        return None
    last = ds[-1]
    wk = [d for d in ds if d <= (date.fromisoformat(last) - timedelta(days=7)).isoformat()]
    prev = dc["ebond"][wk[-1]] if wk else None
    bam = {p["echeance"]: p["taux"] for p in (curves.get(last) or [])}
    rows = []
    for x in dc["ebond"][last]["rows"]:
        mid = (x["sell"] + x["buy"]) / 2 if x["sell"] is not None and x["buy"] is not None else None
        p = next((y for y in (prev["rows"] if prev else []) if y["isin"] == x["isin"]), None)
        pmid = (p["sell"] + p["buy"]) / 2 if p and p["sell"] is not None and p["buy"] is not None else None
        rows.append(dict(x, mid=mid, spread_bp=(x["buy"] - x["sell"]) * 100 if mid is not None else None,
                         bam=bam.get(_dmy(x["maturity"])),
                         d1w_bp=(mid - pmid) * 100 if mid is not None and pmid is not None else None))
    hist = []
    for d in ds:
        sp = [(y["buy"] - y["sell"]) * 100 for y in dc["ebond"][d]["rows"] if y["sell"] is not None and y["buy"] is not None]
        if sp:
            hist.append({"date": d, "avg_spread_bp": sum(sp) / len(sp), "n": len(sp)})
    return {"date": last, "prev_date": wk[-1] if wk else None, "url": dc["ebond"][last]["url"], "rows": rows,
            "history": hist, "n_days": len(ds), "first": ds[0]}


def mod_duration(settle, mat, cpn, y):
    """Duration modifiee (annees) d'un titre a coupons annuels ; <= 1 an : titre monetaire (base 360)."""
    m = (mat - settle).days
    if m <= 365:
        return (m / 360) / (1 + y * m / 360)
    ds = coupon_dates(settle, mat)
    t = [(d - settle).days / 365 for d in ds]
    cf = [cpn + (100 if d == mat else 0) for d in ds]
    pv = [c / (1 + y) ** ti for c, ti in zip(cf, t)]
    return sum(ti * v for ti, v in zip(t, pv)) / sum(pv) / (1 + y)


CARRY_HORIZONS = (30, 91)


def carry_rolldown(curves, ebond, monia):
    """Portage et roll-down de chaque ligne de la courbe BAM, horizons 1 et 3 mois.
    Roll-down : taux de la courbe (regles du pricer) a la maturite residuelle moins l'horizon, a courbe inchangee.
    Portage : (taux - financement) x horizon. Tout est ramene en taux actuariel base 365 pour etre additionnable."""
    ds = sorted(k for k in curves if curves[k])
    if not ds:
        return None
    last = ds[-1]
    d0 = date.fromisoformat(last)
    P = curve_points(curves[last])
    cpn = {x["maturity"]: x["coupon"] for x in (ebond["rows"] if ebond else [])}
    fin = monia[-1]["monia"] / 100 if monia else None
    rows = []
    for m, r, ech in P:
        mat = fr_date(ech)
        y = r if m > 365 else to_act(r, m)
        c = cpn.get(mat.isoformat())
        D = mod_duration(d0, mat, c if c is not None else y * 100, y)
        roll = {}
        for h in CARRY_HORIZONS:
            if m - h <= 0:
                roll[h] = None
                continue
            r2 = curve_rate(P, m - h)
            y2 = r2 if m - h > 365 else to_act(r2, m - h)
            roll[h] = (y - y2) * 1e4
        rows.append({"echeance": ech, "m": m, "years": m / 365, "bam": r * 100, "y_act": y * 100, "coupon": c,
                     "coupon_src": "ebond" if c is not None else "par", "dmod": D, "roll_bp": {str(h): v for h, v in roll.items()}})
    return {"date": last, "fin_default": fin * 100 if fin is not None else None,
            "fin_date": monia[-1]["date"] if monia else None, "horizons": list(CARRY_HORIZONS), "rows": rows}


def liquidity(dc, monia, policy):
    """Placements des excedents du Tresor (montant et taux par jour de reglement) et MONIA."""
    pl = list((dc.get("placements") or {}).values())
    by = {}
    for x in pl:
        d = by.setdefault(x["settle"], {"date": x["settle"], "amount": 0.0, "w": 0.0, "pension": 0.0, "blanc": 0.0, "ops": 0})
        d["amount"] += x["amount"]
        d["w"] += x["amount"] * x["rate"]
        d[x["kind"]] += x["amount"]
        d["ops"] += 1
    days = []
    for k in sorted(by):
        d = by[k]
        days.append({"date": k, "amount": d["amount"], "rate": d["w"] / d["amount"] if d["amount"] else None,
                     "pension": d["pension"], "blanc": d["blanc"], "ops": d["ops"]})
    ops = sorted(pl, key=lambda x: (x["settle"], -x["amount"]), reverse=True)
    return {"days": days, "ops": ops[:40], "monia": monia, "policy": policy}


# ---------------------------------------------------------------- FRED (contexte international)
FRED_SERIES = [("DGS2", "UST 2 ans", "UST 2y", "rate"), ("DGS10", "UST 10 ans", "UST 10y", "rate"),
               ("ECBDFR", "BCE, taux de dépôt", "ECB deposit rate", "rate"),
               ("DEXUSEU", "EUR/USD", "EUR/USD", "fx"), ("DCOILBRENTEU", "Brent ($/b)", "Brent ($/bbl)", "px")]


def fetch_fred_last(series_id, api_key):
    r = requests.get("https://api.stlouisfed.org/fred/series/observations",
                     params={"series_id": series_id, "api_key": api_key, "file_type": "json",
                             "sort_order": "desc", "limit": 15}, timeout=30)
    r.raise_for_status()
    obs = [(o["date"], float(o["value"])) for o in r.json()["observations"] if o["value"] != "."]
    return obs[:2] if len(obs) >= 2 else None


# ---------------------------------------------------------------- formatage de la note
def _f(x, d, lang):
    s = f"{x:,.{d}f}"
    if s.startswith("-"):
        s = "\u2212" + s[1:]
    return s.replace(",", " ").replace(".", ",").replace(" ", " ") if lang == "fr" else s


def _pct(x, lang, d=3):
    return _f(x, d, lang) + (" %" if lang == "fr" else "%")


def _bp(x, lang, d=1):
    half = 0.5 * 10 ** (-d)
    s = _f(abs(x), d, lang)
    sign = "+" if x >= half else ("−" if x <= -half else "")
    if sign == "":
        s = _f(0, d, lang)
    return f"{sign}{s} {'pb' if lang == 'fr' else 'bp'}"


def _dt(iso, lang):
    d = date.fromisoformat(iso)
    if lang == "fr":
        return d.strftime("%d/%m/%Y")
    return f"{d.day} {calendar.month_abbr[d.month]} {d.year}"


def _ech(s, lang):
    """Echeance BAM 'JJ/MM/AAAA' : telle quelle en francais, '18 Jul 2039' en anglais."""
    return s if lang == "fr" else _dt(fr_date(s).isoformat(), lang)


def _tenor_label(key, lang):
    for k, _, fr, en in TENORS:
        if k == key:
            return fr if lang == "fr" else en
    return key


# ---------------------------------------------------------------- assemblage
def build_desk(policy, today=None, fred_key=None, log=print):
    """policy = {"date": "AAAA-MM-JJ", "rate": 2.25} : derniere decision de BAM (data/Decisions_BAM.csv)."""
    today = today or date.today()
    curves, n1 = _sync("curve", fetch_ref_curve, CURVE_WINDOW_DAYS, today)
    auctions, n2 = sync_auctions(today, log)
    log(f"{'Desk : courbes BAM':<30} {len(curves)} jours ({n1} requetes)")
    log(f"{'Desk : adjudications':<30} {len(auctions)} reglements ({n2} requetes)")
    if not curves:
        return None
    dates = sorted(curves)
    last = dates[-1]

    # 1) niveaux par tenor, historique
    tenor_hist = {}
    for iso in dates:
        d0, P = date.fromisoformat(iso), curve_points(curves[iso])
        tenor_hist[iso] = {k: curve_rate(P, tenor_days(d0, n)) for k, n, _, _ in TENORS}

    def ref_before(days):
        lim = (date.fromisoformat(last) - timedelta(days=days)).isoformat()
        c = [d for d in dates if d <= lim]
        return c[-1] if c else None
    comps = {"1d": dates[-2] if len(dates) > 1 else None, "1w": ref_before(7), "1m": ref_before(30)}
    tenors = []
    for k, n, fr, en in TENORS:
        lv = tenor_hist[last][k]
        row = {"key": k, "fr": fr, "en": en, "days": tenor_days(date.fromisoformat(last), n), "level": lv}
        for c, d in comps.items():
            row["d" + c] = (lv - tenor_hist[d][k]) * 1e4 if d and lv is not None and tenor_hist[d][k] is not None else None
        tenors.append(row)

    # 2) ajustement NS sur chaque jour + residus
    fits, resid_hist = {}, {}
    for iso in dates:
        fit, lines = fit_day(curves[iso])
        fits[iso] = {"fit": fit, "lines": lines}
        for ln in lines:
            resid_hist.setdefault(ln["echeance"], []).append((iso, ln["resid_bp"]))
    rc = []
    for ln in fits[last]["lines"]:
        h = [v for _, v in resid_hist[ln["echeance"]]]
        z = mean = sd = None
        if len(h) >= Z_MIN_OBS:
            mean, sd = float(np.mean(h)), float(np.std(h, ddof=1))
            z = (ln["resid_bp"] - mean) / sd if sd > 1e-9 else None
        rc.append(dict(ln, n_obs=len(h), mean_bp=mean, sd_bp=sd, z=z))
    grid = np.linspace(min(0.05, fits[last]["lines"][0]["years"]), fits[last]["lines"][-1]["years"], 160)
    week = comps["1w"]
    chart = {"date": last, "grid": [float(x) for x in grid],
             "fit": [float(v) for v in ns_eval(fits[last]["fit"], grid)],
             "obs": [[ln["years"], ln["act"]] for ln in fits[last]["lines"]],
             "prev_date": week,
             "prev_fit": [float(v) for v in ns_eval(fits[week]["fit"], grid)] if week else None,
             "prev_obs": [[ln["years"], ln["act"]] for ln in fits[week]["lines"]] if week else None}

    # 3) adjudications
    # Controle quotidien de l'API officielle : un appel sur le dernier reglement connu, compare a la page.
    api_status = None
    if bam_api_key() and auctions:
        last_iso = max(auctions)
        try:
            v = fetch_auction_api(date.fromisoformat(last_iso))
            same = v is not None and {k: v[k] for k in ("rows", "total")} == {k: auctions[last_iso][k] for k in ("rows", "total")}
            api_status = {"date": last_iso, "ok": True, "same": same}
            log(f"{'Desk : API BAM adjudications':<30} OK, reglement {last_iso} {'identique a la page' if same else 'DIFFERENT de la page'}")
        except RuntimeError as e:
            api_status = {"date": last_iso, "ok": False, "same": None}
            log(f"{'Desk : API BAM adjudications':<30} ECHEC ({e})")
    dc = _dtfe.sync_dtfe(log)
    reg, fs = load_registry(auctions, dc), first_seen(auctions, curves)
    shown = [iso for iso in sorted(auctions) if iso >= (today - timedelta(days=AUCTION_DISPLAY_DAYS)).isoformat()]
    res = dc.get("results") or {}
    auc = [auction_metrics(iso, auctions[iso], curves, reg, fs, res.get(iso)) for iso in shown]
    n_off = sum(1 for a in auc for r in a["rows"] if r["tmp_off"] is not None and r["quote"] == "price")
    n_px = sum(1 for a in auc for r in a["rows"] if r["allotted"] and r["quote"] == "price")
    log(f"{'Desk : TMP officiels DTFE':<30} {n_off}/{n_px} lignes cotees en prix")
    log(f"{'Desk : registre des lignes':<30} {len(reg)} lignes datees par les communiques du Tresor")

    # 4) MONIA
    monia = sync_monia()
    log(f"{'Desk : MONIA':<30} {len(monia)} jours{' (cache, bkam injoignable)' if _BKAM_DOWN else ''}")

    # 5) international
    glob = []
    if fred_key:
        for sid, fr, en, kind in FRED_SERIES:
            try:
                o = fetch_fred_last(sid, fred_key)
            except Exception:
                o = None
            if o:
                glob.append({"id": sid, "fr": fr, "en": en, "kind": kind, "date": o[0][0], "value": o[0][1],
                             "prev_date": o[1][0], "prev": o[1][1]})

    desk = {"asof": last, "built": today.isoformat(), "comps": comps, "tenors": tenors,
            "fit": {"tau": fits[last]["fit"]["tau"], "beta": fits[last]["fit"]["beta"],
                    "rmse_bp": fits[last]["fit"]["rmse_bp"], "n_days": len(dates), "first_day": dates[0]},
            "richcheap": rc, "chart": chart, "auctions": auc[::-1], "monia": monia[-10:], "global": glob,
            "meetings": sorted(set(BAM_MEETINGS) | set(_bam.load().get("meetings") or [])), "policy": policy, "api_status": api_status}
    eb = ebond_view(dc, curves)
    desk.update(preauction=preauction(dc, auctions, curves), supply=supply(dc, auctions, today), ebond=eb,
                carry=carry_rolldown(curves, eb, monia), liquidity=liquidity(dc, monia[-60:], policy))
    desk["note"] = {lang: build_note(desk, lang) for lang in ("fr", "en")}
    return desk


def _chg(s):
    """Marque une variation (hausse/baisse) : desk.js la colore, la copie texte retire les marqueurs."""
    return "⟦" + s + "⟧"


def build_note(D, lang):
    """Note du matin en sections : [{"h": titre, "lead": phrase ou None, "items": [puces]}].
    Les variations sont entourees de ⟦ ⟧ (vert si +, rouge si −)."""
    fr = lang == "fr"
    T = {t["key"]: t for t in D["tenors"]}
    secs = []

    # Courbe MAD
    moves = [t["d1d"] for t in D["tenors"] if t["d1d"] is not None]
    big = max((abs(x) for x in moves), default=0)
    if big < 1.0:
        trend = "Courbe quasi inchangée" if fr else "Curve broadly unchanged"
    elif all(x > -0.5 for x in moves):
        trend = ("Légère hausse des taux" if big < 3 else "Hausse des taux") if fr else \
                ("Yields slightly higher" if big < 3 else "Yields higher")
    elif all(x < 0.5 for x in moves):
        trend = ("Légère baisse des taux" if big < 3 else "Baisse des taux") if fr else \
                ("Yields slightly lower" if big < 3 else "Yields lower")
    else:
        trend = "Mouvements contrastés" if fr else "Mixed moves"
    w = D["comps"]["1w"]
    items = []
    for key, lab_fr, lab_en in (("2y", "2 ans", "2y"), ("10y", "10 ans", "10y"), ("20y", "20 ans", "20y")):
        t = T[key]
        s = f"{lab_fr if fr else lab_en} : {_pct(t['level'] * 100, lang)}" if fr else f"{lab_en}: {_pct(t['level'] * 100, lang)}"
        if t["d1d"] is not None:
            s += f", {_chg(_bp(t['d1d'], lang))} {'sur 1 jour' if fr else 'on the day'}"
        if w and t["d1w"] is not None:
            s += f", {_chg(_bp(t['d1w'], lang))} {'sur 1 semaine' if fr else 'on the week'}"
        items.append(s)
    s2, s10 = T["2y"], T["10y"]
    slope = (s10["level"] - s2["level"]) * 1e4
    s = (f"Pente 2-10 ans : {_f(slope, 1, lang)} pb" if fr else f"2s10s slope: {_f(slope, 1, lang)} bp")
    if s2["d1d"] is not None and s10["d1d"] is not None:
        s += f", {_chg(_bp(s10['d1d'] - s2['d1d'], lang))} {'sur 1 jour' if fr else 'on the day'}"
    items.append(s)
    head = (f"Courbe BAM du {_dt(D['asof'], lang)}" if fr else f"BAM curve of {_dt(D['asof'], lang)}")
    sub = (f"vs {_dt(D['comps']['1d'], lang)}" + (f" et {_dt(w, lang)}" if w else "")) if fr else \
          (f"vs {_dt(D['comps']['1d'], lang)}" + (f" and {_dt(w, lang)}" if w else ""))
    secs.append({"h": head, "lead": f"{trend} ({sub}).", "items": items})

    # Marche monetaire
    mo = D["monia"]
    if mo:
        last_m = mo[-1]
        pol = D["policy"]["rate"]
        items = [f"MONIA du {_dt(last_m['date'], lang)} : {_pct(last_m['monia'], lang)}, "
                 f"{_bp((last_m['monia'] - pol) * 100, lang)} vs taux directeur ({_pct(pol, lang, 2)})"
                 if fr else
                 f"MONIA on {_dt(last_m['date'], lang)}: {_pct(last_m['monia'], lang)}, "
                 f"{_bp((last_m['monia'] - pol) * 100, lang)} vs the policy rate ({_pct(pol, lang, 2)})"]
        items.append((f"Volume : {_f(last_m['volume'], 0, lang)} MDH" if fr else f"Volume: MAD {_f(last_m['volume'], 0, lang)}m"))
        if len(mo) >= 5:
            avg5 = sum(x["monia"] for x in mo[-5:]) / 5
            items.append(f"Moyenne 5 séances : {_pct(avg5, lang)}" if fr else f"5-day average: {_pct(avg5, lang)}")
        lq = D.get("liquidity")
        if lq and lq["days"]:
            d = lq["days"][-1]
            items.append(f"Placements du Trésor réglés le {_dt(d['date'], lang)} : {_f(d['amount'], 0, lang)} MDH, taux moyen {_pct(d['rate'], lang, 2)}"
                         if fr else f"Treasury cash placements settled on {_dt(d['date'], lang)}: MAD {_f(d['amount'], 0, lang)}m at an average {_pct(d['rate'], lang, 2)}")
        secs.append({"h": "Marché monétaire" if fr else "Money market", "lead": None, "items": items})

    # Derniere adjudication
    if D["auctions"]:
        a = D["auctions"][0]
        items = [(f"{_f(a['allotted'], 0, lang)} MDH levés pour {_f(a['bids'], 0, lang)} MDH soumis "
                  f"(taux de satisfaction {_f(a['served'] * 100, 1, lang)} %)"
                  if fr else
                  f"MAD {_f(a['allotted'], 0, lang)}m raised on MAD {_f(a['bids'], 0, lang)}m of bids "
                  f"({_f(a['served'] * 100, 1, lang)}% served)")]
        served = [r for r in a["rows"] if r["allotted"]]
        for r in served:
            if r["tmp_off"] is not None:
                y = _pct(r["tmp_off"] * 100, lang)
                sp = (f" ({_bp(r['chg_bp'], lang)} vs {'dernier TMP' if fr else 'previous TMP'})" if r["chg_bp"] is not None else "")
            else:
                y = ("TMP DTFE non disponible" if fr else "DTFE TMP not available")
                sp = ""
            amt = (_f(r["allotted"], 0, lang) + " MDH") if fr else ("MAD " + _f(r["allotted"], 0, lang) + "m")
            items.append(f"{r['tenor'] if fr else tenor_en(r['tenor'])} : {amt} {'à' if fr else 'at'} {y}{sp}" if fr else
                         f"{tenor_en(r['tenor'])}: {amt} at {y}{sp}")
        if not served:
            items.append("Aucun montant retenu" if fr else "Nothing allotted")
        unserved = [r["tenor"] if fr else tenor_en(r["tenor"]) for r in a["rows"] if not r["allotted"]]
        if unserved:
            items.append(("Non servi : " if fr else "Not served: ") + ", ".join(unserved))
        secs.append({"h": (f"Adjudication réglée le {_dt(a['settle'], lang)}" if fr else f"Auction settled on {_dt(a['settle'], lang)}"),
                     "lead": None, "items": items})

    # Resultat deja publie par la DTFE, pas encore par BAM
    pa = D.get("preauction")
    if pa and pa["pending"]:
        items = []
        for r in pa["pending"]["rows"]:
            lab = f"{_ech(_dmy(r['maturity']), lang)} ({_pct(r['coupon'], lang, 2)})"
            if r["allotted"]:
                chg = f" ({_bp(r['chg_bp'], lang)} vs {'dernier TMP' if fr else 'previous TMP'})" if r["chg_bp"] is not None else ""
                items.append((f"{lab} : {_f(r['allotted'], 0, lang)} MDH retenus sur {_f(r['bids'], 0, lang)}, TMP {_pct(r['tmp'], lang)}{chg}"
                              if fr else f"{lab}: MAD {_f(r['allotted'], 0, lang)}m allotted of {_f(r['bids'], 0, lang)}m, TMP {_pct(r['tmp'], lang)}{chg}"))
            else:
                items.append(f"{lab} : non servi" if fr else f"{lab}: not allotted")
        secs.append({"h": (f"Résultat de la séance du {_dt(pa['seance'], lang)} (DTFE)" if fr else f"Result of the {_dt(pa['seance'], lang)} session (DTFE)"),
                     "lead": ("Lignes à coupon ; le détail complet arrivera avec la publication de BAM au règlement." if fr
                              else "Coupon lines; full detail follows BAM's publication on settlement."), "items": items})
    # Prochaine adjudication (communique de seance de la DTFE, tant que le resultat n'est pas publie)
    if pa and not pa["result_published"]:
        items = []
        for ln in pa["lines"]:
            lab = ln["tenor"] if fr else tenor_en(ln["tenor"])
            bits = [f"{lab} {_ech(_dmy(ln['maturity']), lang)} ({_pct(ln['coupon'], lang, 2)})"
                    + ("" if ln["isin"] else (" nouvelle ligne" if fr else " new line"))]
            if ln["ebond"] and ln["ebond"]["sell"] is not None:
                bits.append(f"E-Bond {_f(ln['ebond']['sell'], 2, lang)}/{_f(ln['ebond']['buy'], 2, lang)} %"
                            if fr else f"E-Bond {_f(ln['ebond']['sell'], 2, lang)}/{_f(ln['ebond']['buy'], 2, lang)}%")
            if ln["curve"] is not None:
                bits.append((f"courbe BAM {_pct(ln['curve'] * 100, lang)}" if fr else f"BAM curve {_pct(ln['curve'] * 100, lang)}"))
            ls = ln["last_served"]
            if ls:
                bits.append((f"dernier TMP {_pct(ls['tmp'], lang)} le {_dt(ls['auction'], lang)}" if fr
                             else f"last TMP {_pct(ls['tmp'], lang)} on {_dt(ls['auction'], lang)}"))
            items.append(", ".join(bits))
        secs.append({"h": (f"Prochaine adjudication : séance du {_dt(pa['seance'], lang)}" if fr
                           else f"Next auction: session of {_dt(pa['seance'], lang)}"),
                     "lead": (f"Maturités : {pa['tenors']}. Règlement le {_dt(pa['settle'], lang)}." if fr
                              else f"Settlement on {_dt(pa['settle'], lang)}."), "items": items})

    # Rich / cheap
    rc = D["richcheap"]
    if rc:
        cheap = max(rc, key=lambda r: r["resid_bp"])
        rich = min(rc, key=lambda r: r["resid_bp"])
        items = [(f"Plus cheap (taux au-dessus de la courbe) : {_ech(cheap['echeance'], lang)}, {_bp(cheap['resid_bp'], lang)}"
                  if fr else f"Cheapest (yield above the curve): {_ech(cheap['echeance'], lang)}, {_bp(cheap['resid_bp'], lang)}"),
                 (f"Plus rich (taux en dessous de la courbe) : {_ech(rich['echeance'], lang)}, {_bp(rich['resid_bp'], lang)}"
                  if fr else f"Richest (yield below the curve): {_ech(rich['echeance'], lang)}, {_bp(rich['resid_bp'], lang)}")]
        zs = [r for r in rc if r["z"] is not None]
        if zs:
            a = max(zs, key=lambda r: abs(r["z"]))
            items.append(f"Écart le plus inhabituel vs son historique : {_ech(a['echeance'], lang)}, z = {_f(a['z'], 1, lang)} "
                         f"({a['n_obs']} séances, écart moyen {_bp(a['mean_bp'], lang)})"
                         if fr else
                         f"Most unusual residual vs its own history: {_ech(a['echeance'], lang)}, z = {_f(a['z'], 1, lang)} "
                         f"({a['n_obs']} sessions, average residual {_bp(a['mean_bp'], lang)})")
        secs.append({"h": (f"Rich / cheap (Nelson-Siegel, RMSE {_f(D['fit']['rmse_bp'], 1, lang)} pb)" if fr else
                           f"Rich / cheap (Nelson-Siegel, RMSE {_f(D['fit']['rmse_bp'], 1, lang)} bp)"),
                     "lead": None, "items": items})

    # International
    if D["global"]:
        items = []
        for g in D["global"]:
            name = g["fr"] if fr else g["en"]
            if g["kind"] == "rate":
                lvl = _pct(g["value"], lang, 2)
                ch = _bp((g["value"] - g["prev"]) * 100, lang, 0)
            else:
                c = (g["value"] / g["prev"] - 1) * 100
                sgn = "+" if c >= 0.005 else ("−" if c <= -0.005 else "")
                ch = sgn + _f(abs(c) if sgn else 0, 2, lang) + (" %" if fr else "%")
                lvl = _f(g["value"], 4 if g["kind"] == "fx" else 2, lang)
            items.append(f"{name} : {lvl}, {_chg(ch)} ({_dt(g['date'], lang)})" if fr else
                         f"{name}: {lvl}, {_chg(ch)} ({_dt(g['date'], lang)})")
        secs.append({"h": "International", "lead": None, "items": items})

    # Agenda
    nxt = [m for m in D["meetings"] if m >= D["built"]]
    if nxt:
        secs.append({"h": "Agenda", "lead": None,
                     "items": [f"Prochain Conseil de BAM : {_dt(nxt[0], lang)}" if fr else f"Next BAM Council meeting: {_dt(nxt[0], lang)}"]})
    return secs


def tenor_en(label):
    m = re.match(r"(\d+)\s*(semaines|ans|an)", label)
    if not m:
        return label
    return f"{m.group(1)}{'w' if m.group(2) == 'semaines' else 'y'}"
