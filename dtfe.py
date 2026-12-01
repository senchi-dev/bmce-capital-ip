"""DTFE (Direction du Tresor et des Finances Exterieures) : communiques publies en PDF sur finances.gov.ma.

La DTFE n'a pas d'API : chaque PDF est lu (pdfplumber), puis controle. Un PDF qui ne passe pas les controles
n'est pas stocke (il est note en erreur dans le cache et re-tente au plus 3 fois).

Ce qui est lu :
- resultat officiel de chaque adjudication : prix moyen et TMP retenus par ligne (le TMP officiel du Tresor) ;
- communique de seance : lignes offertes, jouissance, date du 1er coupon, echeance, coupon, coupon couru ;
- cotations E-Bond Maroc : meilleurs taux vente/achat affiches par les IVT a la cloture, montant minimum ;
- besoin mensuel du Tresor : fourchette annoncee (milliards de dirhams) ;
- placements des excedents de tresorerie : montant, duree, taux moyen pondere.
"""
import io
import json
import re
from datetime import date, datetime
from pathlib import Path
from urllib.parse import quote, unquote, urljoin

import requests

ROOT = Path(__file__).resolve().parent
CACHE = ROOT / "data" / "dtfe_cache.json"
PAGE = "https://www.finances.gov.ma/fr/Pages/communiques.aspx"
BASE = "https://www.finances.gov.ma/CommuniquesEtAnnonces/dtfe/"
UA = {"User-Agent": "Mozilla/5.0"}
MAX_TRIES = 3
MOIS = {"janvier": 1, "fevrier": 2, "février": 2, "mars": 3, "avril": 4, "mai": 5, "juin": 6, "juillet": 7,
        "aout": 8, "août": 8, "septembre": 9, "octobre": 10, "novembre": 11, "decembre": 12, "décembre": 12}
D = r"\d\d/\d\d/\d{4}"


# ---------------------------------------------------------------- outils
def num(s):
    """'1 210,0' -> 1210.0 ; '2,655%' -> 2.655 ; '+4,2' -> 4.2 ; '-' -> None."""
    if s is None:
        return None
    s = s.strip().replace(" ", "").replace(" ", "").replace(" ", "").replace("%", "").replace("−", "-")
    if s in ("", "-"):
        return None
    return float(s.replace(",", "."))


def iso(s):
    return datetime.strptime(s, "%d/%m/%Y").date().isoformat()


def iso_words(day, month, year):
    return date(int(year), MOIS[month.lower()], int(day)).isoformat()


def flat(t):
    return re.sub(r"\s+", " ", t)


def pdf_text(content):
    import pdfplumber
    with pdfplumber.open(io.BytesIO(content)) as pdf:
        return "\n".join((p.extract_text(layout=True) or "") for p in pdf.pages)


def kind_of(name):
    n = unquote(name).lower()
    if re.search(r"sultat de l.adjudication", n):
        return "result"
    if re.search(r"ance d.adjudication", n):
        return "seance"
    if "cotation des bdt" in n:
        return "ebond"
    if "besoin du mois" in n:
        return "besoin"
    if "placement" in n:
        return "placement"
    return None


# ---------------------------------------------------------------- lecteurs
TOK = re.compile(r"(?<!\S)[+\-−]?\d+(?:[   ]\d{3})*(?:,\d+)?%?(?!\S)|(?<!\S)-(?!\S)")
RES_ROW = re.compile(r"^\s*(MA\d{10}|-)?\s*(?:\d+\s*(?:ans|an|semaines?))?\s*(\d+,\d+)%\s+(" + D + r")\s+(" + D + r")\s+(.*)$")


def parse_result(t):
    """Resultat officiel d'une adjudication. Seules les lignes a coupon (cotees en prix) sont lues : pour les
    13 et 26 semaines, les taux de BAM et de la DTFE sont identiques."""
    f = flat(t)
    a = re.search(r"Date de l.adjudication\s*:?\s*(" + D + ")", f)
    s = re.search(r"Date de r.glement\s*:?\s*(" + D + ")", f)
    if not (a and s) or "RESULTAT DE L" not in f.upper():
        raise ValueError("resultat : dates introuvables")
    rows = []
    for line in t.splitlines():
        m = RES_ROW.match(line)
        if not m:
            continue
        toks = TOK.findall(m.group(5))
        if len(toks) != 8:
            raise ValueError(f"resultat : {len(toks)} valeurs au lieu de 8 sur la ligne {line.strip()!r}")
        v = [num(x) for x in toks]
        r = {"isin": m.group(1) if m.group(1) and m.group(1) != "-" else None, "coupon": num(m.group(2)),
             "emission": iso(m.group(3)), "maturity": iso(m.group(4)),
             "bids": v[0], "pmp_bids": v[1], "tmp_bids": v[2], "allotted": v[3], "pmp": v[4], "tmp": v[5],
             "last_tmp": v[6], "chg_bp": v[7]}
        if r["allotted"] and r["tmp"] is None:
            raise ValueError(f"resultat : ligne servie sans TMP : {line.strip()!r}")
        r["quote"] = "price" if r["pmp"] is not None or r["pmp_bids"] is not None else "rate"
        if r["tmp"] is not None and not (0 < r["tmp"] < 15):
            raise ValueError(f"resultat : TMP hors bornes {r['tmp']}")
        rows.append(r)
    if not rows:
        raise ValueError("resultat : aucune ligne a coupon lue")
    return {"auction": iso(a.group(1)), "settle": iso(s.group(1)), "rows": rows}


SEA_ROW = re.compile(r"(MA\d{10})\s+(.*?)\s+(" + D + r")\s+(" + D + r")\s+(" + D + r")\s+(\d+,\d+)%\s+[\d ]+?\s+(\d{1,3}(?: \d{3})*,\d+)\s*$")
SEA_NEW = re.compile(r"^\s*(\d+\s*(?:ans|an|semaines?))\s+(" + D + r")\s+(" + D + r")\s+(\d+,\d+)%\s*$")


def parse_seance(t):
    """Communique de seance : maturites offertes, lignes assimilees (ISIN, jouissance, 1er coupon, echeance,
    coupon, coupon couru pour 100 000 DH au reglement) et nouvelles lignes (sans ISIN)."""
    f = flat(t)
    m = re.search(r"s.ance d.adjudication du \w+ (\d{1,2}) (\w+) (\d{4})", f)
    s = re.search(r"r.glement des bons souscrits interviendra le \w+ (\d{1,2}) (\w+) (\d{4})", f)
    if not (m and s):
        raise ValueError("seance : dates introuvables")
    mats = re.search(r"maturit.s (?:concern.es sont les bons . )?(.*?)(?:\.|Les bons)", f)
    lines, new = [], []
    for line in t.splitlines():
        r = SEA_ROW.search(line)
        if r:
            lines.append({"isin": r.group(1), "tenor": re.sub(r"\s+", " ", r.group(2)).replace("semaine s", "semaines"),
                          "jouissance": iso(r.group(3)), "first_coupon": iso(r.group(4)), "maturity": iso(r.group(5)),
                          "coupon": num(r.group(6)), "cc": num(r.group(7))})
            continue
        n = SEA_NEW.match(line)
        if n:
            new.append({"tenor": n.group(1), "jouissance": iso(n.group(2)), "maturity": iso(n.group(3)),
                        "coupon": num(n.group(4))})
    return {"seance": iso_words(*m.groups()), "settle": iso_words(*s.groups()),
            "tenors": mats.group(1).strip() if mats else None, "lines": lines, "new": new}


EB_ROW = re.compile(r"(MA\d{10})\s+(" + D + r")\s+(\d+,\d+)\s+(\d+,\d+|-)\s+(\d+,\d+|-)\s+(\d+)\s*$")


def parse_ebond(t):
    """Cotations E-Bond : taux a la vente (offre des IVT, le plus bas) et a l'achat (demande, le plus haut)."""
    m = re.search(r"cl.ture de la s.ance du (" + D + ")", flat(t))
    if not m:
        raise ValueError("ebond : date introuvable")
    rows = []
    for line in t.splitlines():
        r = EB_ROW.search(line)
        if r:
            sell, buy = num(r.group(4)), num(r.group(5))
            if sell is not None and buy is not None and sell > buy:
                raise ValueError(f"ebond : vente {sell} > achat {buy} sur {r.group(1)}")
            rows.append({"isin": r.group(1), "maturity": iso(r.group(2)), "coupon": num(r.group(3)),
                         "sell": sell, "buy": buy, "min_mdh": int(r.group(6))})
    if not rows:
        raise ValueError("ebond : aucune ligne")
    return {"date": iso(m.group(1)), "rows": rows}


def parse_besoin(t):
    f = flat(t)
    m = re.search(r"au titre du mois (?:de |d'|d’)?\s*(\w+) (\d{4}) portera sur un montant se situant entre ([\d,]+) et ([\d,]+) milliards", f)
    if not m:
        raise ValueError("besoin : phrase introuvable")
    lo, hi = num(m.group(3)), num(m.group(4))
    if not (0 <= lo <= hi < 100):
        raise ValueError(f"besoin : fourchette incoherente {lo}-{hi}")
    return {"month": f"{int(m.group(2)):04d}-{MOIS[m.group(1).lower()]:02d}", "lo": lo, "hi": hi}


def parse_placement(t):
    f = flat(t)
    s = re.search(r"Date de r.glement (\d{1,2}) (\w+) (\d{4})", f)
    e = re.search(r"Date d.\S*ch.ance (\d{1,2}) (\w+) (\d{4})", f)
    d = re.search(r"Dur.e (\d+) jours?", f)
    a = re.search(r"Montant plac. ([\d ]+?) ?MDH", f)
    r = re.search(r"Taux moyen pond.r. (\d+,\d+) ?%", f)
    if not all((s, e, d, a, r)):
        raise ValueError("placement : champ manquant")
    kind = "pension" if "prise en pension" in f else ("blanc" if "en blanc" in f else None)
    if kind is None:
        raise ValueError("placement : nature inconnue")
    out = {"settle": iso_words(*s.groups()), "maturity": iso_words(*e.groups()), "days": int(d.group(1)),
           "amount": num(a.group(1)), "rate": num(r.group(1)), "kind": kind}
    if (date.fromisoformat(out["maturity"]) - date.fromisoformat(out["settle"])).days != out["days"]:
        raise ValueError("placement : duree incoherente avec les dates")
    return out


PARSERS = {"result": parse_result, "seance": parse_seance, "ebond": parse_ebond, "besoin": parse_besoin,
           "placement": parse_placement}


# ---------------------------------------------------------------- cache et synchronisation
def load_cache():
    if CACHE.exists():
        return json.loads(CACHE.read_text(encoding="utf-8"))
    return {"files": {}}


def save_cache(c):
    CACHE.write_text(json.dumps(c, ensure_ascii=False, indent=0, sort_keys=True), encoding="utf-8")


def listing(session=None):
    """Liens PDF de la DTFE sur la page des communiques (environ un mois de publications)."""
    s = session or requests
    r = s.get(PAGE, headers=UA, timeout=40)
    r.raise_for_status()
    links = re.findall(r'href="([^"]*CommuniquesEtAnnonces/dtfe/[^"]+\.pdf)"', r.text)
    out = []
    for h in links:
        u = urljoin(PAGE, h.replace("&amp;", "&")).replace("http://", "https://")
        u = u.split("CommuniquesEtAnnonces/")[0] + "CommuniquesEtAnnonces/" + quote(unquote(u.split("CommuniquesEtAnnonces/")[1]))
        if kind_of(u) and u not in out:
            out.append(u)
    return out


def ingest(c, url, content):
    """Lit un PDF et le range dans le cache. Leve ValueError si le contenu ne passe pas les controles."""
    k = kind_of(url)
    p = PARSERS[k](pdf_text(content))
    if k == "result":
        c.setdefault("results", {})[p["settle"]] = dict(p, url=url)
    elif k == "seance":
        c.setdefault("seances", {})[p["seance"]] = dict(p, url=url)
    elif k == "ebond":
        c.setdefault("ebond", {})[p["date"]] = dict(p, url=url)
    elif k == "besoin":
        c.setdefault("besoin", {})[p["month"]] = dict(p, url=url)
    elif k == "placement":
        c.setdefault("placements", {})[url] = p
    return k, p


def fetch_urls(c, urls, log=print, session=None):
    s = session or requests.Session()
    n_ok = n_err = 0
    for u in urls:
        f = c["files"].get(u)
        if f and (f["status"] == "ok" or f.get("tries", 0) >= MAX_TRIES):
            continue
        try:
            r = s.get(u, headers=UA, timeout=40)
            r.raise_for_status()
            if not r.content.startswith(b"%PDF"):
                raise ValueError("pas un PDF")
            ingest(c, u, r.content)
            c["files"][u] = {"status": "ok", "kind": kind_of(u), "at": date.today().isoformat()}
            n_ok += 1
        except Exception as e:
            c["files"][u] = {"status": "err", "kind": kind_of(u), "tries": (f or {}).get("tries", 0) + 1, "err": str(e)[:200]}
            n_err += 1
            log(f"DTFE : ECHEC {unquote(u.rsplit('/', 1)[-1])} : {e}")
    return n_ok, n_err


def sync_dtfe(log=print):
    """Lit la page des communiques et integre les nouveaux PDF. Ne leve jamais : sans reseau, le cache sert."""
    c = load_cache()
    try:
        s = requests.Session()
        urls = listing(s)
        n_ok, n_err = fetch_urls(c, urls, log, s)
        save_cache(c)
        log(f"{'DTFE : communiques':<30} {len(urls)} PDF listes, {n_ok} nouveaux lus, {n_err} en erreur")
    except Exception as e:
        log(f"{'DTFE : communiques':<30} page injoignable ({e.__class__.__name__}), cache utilise")
    return c


if __name__ == "__main__":
    sync_dtfe()
