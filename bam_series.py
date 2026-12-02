"""Series BAM mises a jour automatiquement (a lancer depuis une machine qui atteint bkam.ma) :
- MONIA : export CSV officiel de la page de l'indice (environ 4 ans de seances) et les dernieres seances de la page ;
- inflation et inflation sous-jacente : fichier xlsx lie sur la page BAM ;
- taux directeur : serie quotidienne du graphique de la page d'accueil, et table « Historique des decisions » ;
- reunions du Conseil : evenement annonce sur la page d'accueil.

Tout est range dans data/bam_series.json et complete les fichiers saisis a la main (qui gardent l'ancien
historique). Une source qui ne passe pas les controles est ignoree : le cache precedent reste.
"""
import csv
import html as _html
import io
import json
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote

import requests

ROOT = Path(__file__).resolve().parent
CACHE = ROOT / "data" / "bam_series.json"
DECISIONS = ROOT / "data" / "Decisions_BAM.csv"
UA = {"User-Agent": "Mozilla/5.0"}
SITE = "https://www.bkam.ma"
MONIA_PAGE = SITE + "/Marches/Principaux-indicateurs/Marche-monetaire/Indice-monia-moroccan-overnight-index-average"
INFL_PAGE = SITE + "/Statistiques/Prix/Inflation-et-inflation-sous-jacente"
HIST_PAGE = SITE + "/Politique-monetaire/Cadre-strategique/Decision-de-la-politique-monetaire/Historique-des-decisions"
MOIS = {"janvier": 1, "février": 2, "fevrier": 2, "mars": 3, "avril": 4, "mai": 5, "juin": 6, "juillet": 7,
        "août": 8, "aout": 8, "septembre": 9, "octobre": 10, "novembre": 11, "décembre": 12, "decembre": 12}


def load():
    if CACHE.exists():
        return json.loads(CACHE.read_text(encoding="utf-8"))
    return {}


def _num(s):
    s = re.sub(r"[\s%  ]", "", str(s)).replace(",", ".").replace("−", "-")
    return float(s) if s not in ("", "-", "nan", "None") else None


def _iso(s):
    return datetime.strptime(s.strip(), "%d/%m/%Y").date().isoformat()


# ---------------------------------------------------------------- lecteurs (sans reseau)
def parse_monia_csv(text):
    """{date de reference: [MONIA en %, volume MDH]}."""
    out = {}
    for row in csv.reader(io.StringIO(text), delimiter=";"):
        if len(row) >= 3 and re.match(r"\d\d/\d\d/\d{4}$", row[2].strip()):
            v = _num(row[0])
            if v is None:
                continue
            if not 0 < v < 10:
                raise ValueError(f"MONIA hors bornes : {v}")
            out[_iso(row[2])] = [v, _num(row[1])]
    if len(out) < 200:
        raise ValueError(f"export MONIA trop court : {len(out)} seances")
    return out


def parse_inflation_xlsx(content):
    """{AAAA-MM: [inflation, sous-jacente]} en % sur un an."""
    import pandas as pd
    df = pd.read_excel(io.BytesIO(content))
    cols = [str(c).strip().lower() for c in df.columns]
    if cols[:3] != ["mois", "inflation", "inflation sous-jacente"]:
        raise ValueError(f"inflation : colonnes inattendues {cols}")
    out = {}
    for r in df.itertuples(index=False):
        if pd.isna(r[0]):
            continue
        ym = pd.to_datetime(r[0]).strftime("%Y-%m")
        g, c = (None if pd.isna(x) else _num(x) for x in (r[1], r[2]))
        if any(x is not None and not -10 < x < 30 for x in (g, c)):
            raise ValueError(f"inflation hors bornes {ym} : {g} {c}")
        if ym in out:
            raise ValueError(f"inflation : mois en double {ym}")
        out[ym] = [g, c]
    if len(out) < 90:
        raise ValueError(f"inflation : serie trop courte ({len(out)} mois)")
    return out


def parse_home(page):
    """(taux directeur par jour, reunions du Conseil annoncees)."""
    m = re.search(r"policy_rate_json_data = eval\('(\[.*?\])'\)", page)
    if not m:
        raise ValueError("accueil : serie du taux directeur introuvable")
    rate = {}
    for x, y in re.findall(r"x:(\d+),y:([\d.]+)", m.group(1)):
        d = (datetime.fromtimestamp(int(x) / 1000, tz=timezone.utc) + timedelta(hours=2)).date().isoformat()
        v = float(y)
        if not 0 < v < 15:
            raise ValueError(f"taux directeur hors bornes : {v}")
        rate[d] = v
    meetings = set()
    for d, mois, y in re.findall(r"R.union du Conseil de la Banque\s*-\s*(\d{1,2})(?:er)? (\w+) (\d{4})", _html.unescape(page)):
        if mois.lower() in MOIS:
            meetings.add(date(int(y), MOIS[mois.lower()], int(d)).isoformat())
    return rate, sorted(meetings)


def parse_history(page):
    """{date d'effet: taux} de la table officielle « Historique des decisions »."""
    out = {}
    for row in re.findall(r"<tr.*?</tr>", page, re.S):
        c = [_html.unescape(re.sub(r"<[^>]+>", " ", x)).strip() for x in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", row, re.S)]
        if len(c) >= 2 and re.match(r"\d\d/\d\d/\d{4}$", c[0]) and c[1]:
            v = _num(c[1])
            if v is not None and 0 < v < 15:
                out[_iso(c[0])] = v
    if len(out) < 50:
        raise ValueError(f"historique des decisions trop court : {len(out)}")
    return out


# ---------------------------------------------------------------- decisions : fichier + ajouts automatiques
def merge_decisions(base, cache, today=None, log=lambda *_: None):
    """base : [(date, taux)] du fichier. Ajoute les decisions posterieures :
    1. table officielle de BAM (dates d'effet) ; 2. a defaut, une reunion passee depuis au moins 3 jours, avec le
    taux affiche par BAM apres elle. Une decision deja presente (a 4 jours pres) n'est jamais ajoutee deux fois."""
    today = today or date.today()
    rows = list(base)

    def near(d):
        return next((r for r in rows if abs((date.fromisoformat(r[0]) - date.fromisoformat(d)).days) <= 4), None)
    last_file = base[-1][0]
    for d, v in sorted((cache.get("history") or {}).items()):
        if d <= last_file:
            continue
        r = near(d)
        if r is None:
            rows.append((d, v))
        elif abs(r[1] - v) > 1e-9:
            log(f"ATTENTION decisions : {r[0]} = {r[1]} dans le fichier, {d} = {v} dans la table BAM")
        rows.sort()
    rate = cache.get("policy") or {}
    for m in sorted(cache.get("meetings") or []):
        if m <= last_file or near(m) or (today - date.fromisoformat(m)).days < 3:
            continue
        after = [k for k in sorted(rate) if k >= (date.fromisoformat(m) + timedelta(days=3)).isoformat()]
        if after:
            rows.append((m, rate[after[0]]))
            rows.sort()
    return rows


def file_decisions():
    with open(DECISIONS, encoding="utf-8") as f:
        return [(r["date"], float(r["taux"])) for r in csv.DictReader(f)]


def decisions(log=lambda *_: None):
    return merge_decisions(file_decisions(), load(), log=log)


# ---------------------------------------------------------------- synchronisation
def _link(page, pattern):
    m = re.search(pattern, page)
    if not m:
        raise ValueError("lien introuvable sur la page")
    return SITE + quote(_html.unescape(m.group(1)), safe="/?=&%")


def sync(log=print):
    """Rafraichit chaque source separement. Ne leve jamais. Renvoie True si tout a ete lu."""
    c = load()
    s = requests.Session()
    s.headers.update(UA)
    today = date.today().isoformat()
    ok = True

    def get(url, timeout=90):
        r = s.get(url, timeout=timeout)
        r.raise_for_status()
        return r

    def step(name, fn):
        nonlocal ok
        try:
            info = fn()
            c.setdefault("fetched", {})[name] = today
            log(f"{'BAM series : ' + name:<30} {info}")
        except Exception as e:
            ok = False
            log(f"{'BAM series : ' + name:<30} ECHEC ({e.__class__.__name__}: {str(e)[:120]})")

    def monia():
        for k in range(3):                       # BAM sert parfois la page sans le bouton d'export
            page = get(MONIA_PAGE).text
            if "/export/blockcsv/" in page:
                break
        data = parse_monia_csv(get(_link(page, r'href="(/export/blockcsv/[^"]+)"'), 180).content.decode("utf-8", "replace"))
        import desk
        for r in desk.parse_monia(page):          # la page a parfois une seance d'avance sur l'export
            data[r["date"]] = [r["monia"], r["volume"]]
        c.setdefault("monia", {}).update(data)
        return f"{len(c['monia'])} seances, derniere {max(c['monia'])}"

    def inflation():
        link = _link(get(INFL_PAGE).text, r'href="(/content/download/[^"]*[Ii]nflation[^"]*\.xlsx)"')
        c["inflation"] = parse_inflation_xlsx(get(link).content)
        return f"{len(c['inflation'])} mois, dernier {max(c['inflation'])}"

    def home():
        rate, meetings = parse_home(get(SITE).text)
        c.setdefault("policy", {}).update(rate)
        c["meetings"] = sorted(set(c.get("meetings") or []) | set(meetings))
        return f"taux directeur {rate[max(rate)]} % au {max(rate)}, reunions annoncees {meetings or 'aucune'}"

    def history():
        c["history"] = parse_history(get(HIST_PAGE).text)
        return f"{len(c['history'])} decisions, derniere {max(c['history'])}"

    for name, fn in (("monia", monia), ("inflation", inflation), ("taux directeur", home), ("decisions", history)):
        step(name, fn)
    CACHE.write_text(json.dumps(c, ensure_ascii=False, indent=0, sort_keys=True), encoding="utf-8")
    return ok


if __name__ == "__main__":
    sync()
