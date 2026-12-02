"""Genere un dashboard HTML autonome (World_Data_Dashboard.html) a partir des series FRED.
- Sidebar cliquable (une donnee = une entree)
- Graphique SVG interactif fait main (zero dependance externe)
- Granularite Mensuel / Trimestriel / Annuel (agregation cote client)
- Tooltip au survol : date + valeur exacte du point
Donnees mensuelles calees sur 2006 (debut des decisions BAM), embarquees en JSON.
"""
import json
import os
import shutil
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
import requests

from stats import compute_stats
from theory import build_theory
from narratives import NARRATIVES
from narratives_en import NARRATIVES_EN
from i18n_data import (SECTION_EN, GROUP_EN, UNIT_EN, NAME_EN, LABEL_EN, NOTES_EN,
                        TOPIC_NAME_EN, TOPIC_SOURCE_EN)

# Cle FRED : variable d'environnement (Vercel / GitHub Actions) sinon config locale (dev, gitignoree).
API_KEY = os.environ.get("FRED_API_KEY")
if not API_KEY:
    from config_api_fred import API_KEY  # dev local uniquement

ROOT = Path(__file__).resolve().parent
DATADIR = ROOT / "data"
ASSETS = ROOT / "assets"
MONIA_FILE = DATADIR / "MONIA.xlsx"
INFLATION_FILE = DATADIR / "Inflation_BAM.xlsx"
IPAI_FILE = DATADIR / "IPAI_BAM.xlsx"
OUTPUT_GAP_FILE = DATADIR / "Output_gap.csv"
DEPOTS_FILE = DATADIR / "Depots_terme.csv"
TAUX_DEB_FILE = DATADIR / "Taux_debiteurs.xlsx"   # ancien fichier 2010-2017
ICM_FILE = DATADIR / "ICM_HCP.csv"
DECISIONS_FILE = DATADIR / "Decisions_BAM.csv"
EMC_FILE = DATADIR / "EMC_series.xlsx"
IPIEM_FILE = DATADIR / "IPIEM_base2015.csv"
FIN_PUB_FILE = DATADIR / "Finances_publiques.csv"
# Exports recents (un ou plusieurs) : tout data/Taux_debiteurs_*.csv est fusionne automatiquement.

OBS = "https://api.stlouisfed.org/fred/series/observations"
DEBUT = "2006-01-01"

DEST = ROOT / "public"
FICHIER = DEST / "index.html"

BLEU, ORANGE, VERT = "#0092EF", "#F28C28", "#14A38B"
ROUGE, VIOLET = "#E5484D", "#8B7CF0"

# id -> (nom, SECTION, groupe, unite, decimales, agg, courbes)
#   SECTION = grande categorie (bloc depliable de la sidebar). Pour ajouter d'autres
#   grandes categories (Sources nationales, Marches...), tagguer les nouvelles series
#   avec un nouveau nom de section : elles apparaitront dans leur propre bloc.
#   groupe  = sous-theme a l'interieur de la section.
#   agg     = "eop" (niveau fin de periode, pour les taux directeurs) ou "avg" (moyenne).
#   courbe  = (label, [ids FRED a raccorder], units, couleur).
INTL = "Environnement international"
CONFIG = [
    ("bce", "Taux directeur BCE", INTL, "Taux directeurs", "%", 2, "eop",
     [("Refi", ["ECBMRRFR"], "lin", BLEU), ("Depot", ["ECBDFR"], "lin", ORANGE)]),
    ("fed", "Taux directeur FED (cible)", INTL, "Taux directeurs", "%", 2, "eop",
     [("Cible Fed", ["DFEDTAR", "DFEDTARU"], "lin", BLEU)]),  # cible unique ->2008, puis fourchette haute
    ("infl_us", "Inflation US", INTL, "Inflation", "% sur 12 mois", 2, "avg",
     [("Inflation US", ["CPIAUCSL"], "pc1", BLEU)]),
    ("infl_ze", "Inflation zone euro", INTL, "Inflation", "% sur 12 mois", 2, "avg",
     [("Inflation ZE", ["CP0000EZ19M086NEST"], "pc1", BLEU)]),
    ("eurusd", "Change EUR / USD", INTL, "Marche & matieres premieres", "USD pour 1 EUR", 4, "avg",
     [("EUR/USD", ["DEXUSEU"], "lin", BLEU)]),
    ("brent", "Petrole Brent", INTL, "Marche & matieres premieres", "USD / baril", 1, "avg",
     [("Brent", ["POILBREUSDM"], "lin", BLEU)]),
    ("food", "Indice prix alimentaires mondiaux", INTL, "Marche & matieres premieres", "indice (2016=100)", 1, "avg",
     [("FAO/FMI", ["PFOODINDEXM"], "lin", BLEU)]),
    ("gepu", "Incertitude politique eco mondiale", INTL, "Risque", "indice GEPU", 0, "avg",
     [("GEPU", ["GEPUCURRENT"], "lin", BLEU)]),
]


def observations(series_id, units, agg):
    r = requests.get(OBS, params={
        "series_id": series_id, "api_key": API_KEY, "file_type": "json",
        "units": units, "frequency": "m", "aggregation_method": agg,
        "observation_start": DEBUT,
    }, timeout=30)
    r.raise_for_status()
    pts = {}
    for o in r.json()["observations"]:
        if o["value"] != ".":
            pts[o["date"][:7]] = round(float(o["value"]), 6)  # cle "YYYY-MM"
    return pts


def stitch(ids, units, agg):
    """Raccorde plusieurs series FRED en une seule (la derniere prime en cas de recouvrement)."""
    merged = {}
    for fid in ids:
        merged.update(observations(fid, units, agg))
    return merged


def load_monia():
    """MONIA quotidien (fichier BAM) -> moyenne mensuelle, en %. Cle 'YYYY-MM'."""
    df = pd.read_excel(MONIA_FILE)[["Date", "MONIA"]].dropna()
    df["ym"] = pd.to_datetime(df["Date"]).dt.strftime("%Y-%m")
    moy = df.groupby("ym")["MONIA"].mean() * 100        # fraction -> pourcentage
    return {k: round(float(v), 6) for k, v in moy.items()}


def _num_fr(v):
    """Convertit un nombre ou une chaine FR ('\xa00,4') en float ; None si vide."""
    if pd.isna(v):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).replace("\xa0", "").replace(" ", "").replace(",", ".").strip()
    return float(s) if s else None


def load_output_gap():
    """Output gap construit (3 methodes BAM), CSV annuel -> {AAAA-07: valeur}."""
    import csv
    hp, fdp, mss = {}, {}, {}
    with open(OUTPUT_GAP_FILE, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            ym = f"{row['annee']}-07"          # point place au milieu de l'annee
            if row.get("gap_hp"):
                hp[ym] = round(float(row["gap_hp"]), 2)
            if row.get("gap_fdp"):
                fdp[ym] = round(float(row["gap_fdp"]), 2)
            if row.get("gap_mss"):
                mss[ym] = round(float(row["gap_mss"]), 2)
    return hp, fdp, mss


def _hp_trend(y, lam):
    y = np.asarray(y, float); n = len(y)
    D = np.zeros((n - 2, n))
    for i in range(n - 2):
        D[i, i], D[i, i + 1], D[i, i + 2] = 1.0, -2.0, 1.0
    return np.linalg.solve(np.eye(n) + lam * D.T @ D, y)


def load_output_gap_q():
    """Output gap TRIMESTRIEL par filtre HP (lambda=1600) sur le PIB reel trimestriel (I4276, mod 725)."""
    j = requests.get("https://bds.hcp.ma/api/v1/indicators/I4276", timeout=20).json()
    def qidx(p):
        y, q = p.split("T"); return int(y) * 4 + int(q)
    lvl = {}
    for p in j["periods"]:
        cell = j["data"].get(f"725_{p}")
        if cell and cell["value"] not in (None, ""):
            lvl[p] = float(str(cell["value"]).replace("\xa0", "").replace(",", "."))
    order = sorted(lvl, key=qidx)
    logY = np.log([lvl[p] for p in order])
    gap = 100 * (logY - _hp_trend(logY, 1600))
    mq = {"1": "02", "2": "05", "3": "08", "4": "11"}
    out = {}
    for i, p in enumerate(order):
        y, q = p.split("T")
        out[f"{y}-{mq[q]}"] = round(float(gap[i]), 2)
    return out


def load_ipai():
    """Indice des prix des actifs immobiliers (fichier BAM/ANCFCC), trimestriel, base 100=T1 2006.
    Renvoie (global, residentiel) : dicts 'YYYY-MM' (trimestre au mois median)."""
    import re
    df = pd.read_excel(IPAI_FILE, sheet_name="Global", header=1)
    df.columns = [str(c).strip() for c in df.columns]   # noms de colonnes avec espaces parasites
    df = df.rename(columns={df.columns[0]: "Trim"})
    mq = {1: "02", 2: "05", 3: "08", 4: "11"}
    glob, resid = {}, {}
    for _, r in df.iterrows():
        m = re.match(r"\s*T\s*([1-4])[-\s]*(\d{4})", str(r["Trim"]))
        if not m:
            continue
        q, y = int(m.group(1)), int(m.group(2))
        ym = f"{y}-{mq[q]}"
        if pd.notna(r.get("Global")):
            glob[ym] = round(float(r["Global"]), 2)
        if pd.notna(r.get("Résidentiel")):
            resid[ym] = round(float(r["Résidentiel"]), 2)
    return glob, resid


def load_hcp_pib():
    """PIB reel trimestriel (HCP API, I4276, modalite 725) -> croissance en glissement annuel (%).
    Cle de sortie 'YYYY-MM' (trimestre place a son mois median)."""
    j = requests.get("https://bds.hcp.ma/api/v1/indicators/I4276", timeout=20).json()
    niv = {}
    for p in j["periods"]:                       # p = 'YYYYTQ'
        cell = j["data"].get(f"725_{p}")
        if cell and cell["value"] not in (None, ""):
            niv[p] = float(str(cell["value"]).replace("\xa0", "").replace(",", "."))
    mois_q = {"1": "02", "2": "05", "3": "08", "4": "11"}   # milieu de trimestre
    croissance = {}
    for p in niv:
        y, q = p.split("T")
        prev = f"{int(y) - 1}T{q}"               # meme trimestre, annee precedente
        if prev in niv and niv[prev]:
            g = (niv[p] / niv[prev] - 1) * 100
            croissance[f"{y}-{mois_q[q]}"] = round(g, 2)
    return croissance


def load_inflation_bam():
    """Inflation globale et sous-jacente (fichier BAM), mensuel, deja en % YoY."""
    df = pd.read_excel(INFLATION_FILE)
    df.columns = ["Mois", "glob", "core"]
    df["ym"] = pd.to_datetime(df["Mois"]).dt.strftime("%Y-%m")
    glob, core = {}, {}
    for r in df.itertuples():
        g, c = _num_fr(r.glob), _num_fr(r.core)
        if g is not None:
            glob[r.ym] = round(g, 3)
        if c is not None:
            core[r.ym] = round(c, 3)
    return glob, core


_MOIS_FR = {"janvier": "01", "février": "02", "fevrier": "02", "mars": "03", "avril": "04",
            "mai": "05", "juin": "06", "juillet": "07", "août": "08", "aout": "08",
            "septembre": "09", "octobre": "10", "novembre": "11", "décembre": "12", "decembre": "12"}


def load_depots():
    """Taux moyens ponderes des depots a terme (fichier BAM), mensuel, en %.
    Renvoie (6 mois, 12 mois) : dicts 'YYYY-MM'. Fichier separateur ';', mois FR, valeurs '2,51 %'."""
    import csv
    d6, d12 = {}, {}
    with open(DEPOTS_FILE, encoding="utf-8") as f:
        rows = list(csv.reader(f, delimiter=";"))
    for row in rows:
        if len(row) < 3 or "-" not in row[0]:      # saute titre et en-tete
            continue
        mois, an = row[0].split("-")
        mm = _MOIS_FR.get(mois.strip().lower())
        if not mm:
            continue
        ym = f"{an.strip()}-{mm}"
        v6 = _num_fr(row[1].replace("%", ""))
        v12 = _num_fr(row[2].replace("%", ""))
        if v6 is not None:
            d6[ym] = round(v6, 2)
        if v12 is not None:
            d12[ym] = round(v12, 2)
    return d6, d12


def load_icm():
    """Indice de Confiance des Menages (HCP, Enquete Nationale de Conjoncture aupres des Menages).
    Fichier de donnees officiel HCP (2008 T1 -> 2025 T2) + 4 trimestres recents des notes trimestrielles.
    Trimestriel, echelle 0-200 (100 = neutre). Cle 'YYYY-MM' au mois median du trimestre."""
    import csv, re
    mq = {"1": "02", "2": "05", "3": "08", "4": "11"}
    out = {}
    with open(ICM_FILE, encoding="utf-8") as f:
        for row in csv.reader(f):
            if len(row) < 5:
                continue
            m = re.match(r"\s*([1-4])T\s*(\d{4})", row[3])   # "1T 2008"
            if not m:
                continue
            v = _num_fr(row[4])
            if v is not None:
                out[f"{m.group(2)}-{mq[m.group(1)]}"] = round(v, 1)
    # Trimestres posterieurs au fichier officiel, releves dans les communiques trimestriels HCP :
    recents = {"2025-08": 53.6, "2025-11": 57.6, "2026-02": 64.4, "2026-05": 60.1}
    out.update(recents)
    return out


def load_emc():
    """Enquete mensuelle de conjoncture industrie (BAM). Fichier de series propre (soldes d'opinion).
    Renvoie (tuc, soldes) : tuc = {'YYYY-MM': taux}, soldes = {cle: {'YYYY-MM': solde}} pour la branche Global.
    Mensuel 2010-01 -> 2026-06."""
    tuc_df = pd.read_excel(EMC_FILE, sheet_name="TUC")
    tuc_df.columns = ["Mois", "TUC"]
    tuc_df = tuc_df.dropna()
    tuc = {pd.to_datetime(r.Mois).strftime("%Y-%m"): round(float(r.TUC), 1) for r in tuc_df.itertuples()}

    df = pd.read_excel(EMC_FILE, sheet_name="indicateur par branche")
    df.columns = ["Mois", "Branche", "Indicateur", "Solde"]
    g = df[df["Branche"] == "Global"].dropna(subset=["Indicateur", "Solde"])
    libelles = {
        "prod":   "Evolution de la production par rapport au mois précédent",
        "ventes": "Evolution des ventes par rapport au mois précédent",
        "cmd":    "Niveau des carnets de commandes par rapport au mois précédent",
        "prix":   "Evolution des prix des produits finis par rapport au mois précédent",
    }
    soldes = {}
    for cle, lab in libelles.items():
        sub = g[g["Indicateur"] == lab]
        soldes[cle] = {pd.to_datetime(r.Mois).strftime("%Y-%m"): round(float(r.Solde), 1) for r in sub.itertuples()}
    return tuc, soldes


def _hcp_num(v):
    return float(str(v).replace("\xa0", "").replace(" ", "").replace(",", "."))


def load_finances_publiques():
    """Finances publiques du Trésor (HCP Annuaires statistiques, assemblés), annuel 2006-2024, en milliards DH.
    Renvoie {cle_metrique: {'YYYY-07': valeur}} pour recettes, depenses, deficit, dette."""
    import csv
    out = {"recettes": {}, "depenses": {}, "deficit": {}, "dette": {}}
    with open(FIN_PUB_FILE, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            ym = f"{row['annee']}-07"
            for k in out:
                if row.get(k) not in (None, ""):
                    out[k][ym] = round(float(row[k]), 1)
    return out


def load_ipiem():
    """Indice de la production industrielle, energetique et miniere (IPIEM, HCP, base 2015), trimestriel.
    Assemble a partir des notes trimestrielles HCP (docx). 3 secteurs. Cle 'YYYY-MM' (mois median du trimestre).
    Renvoie {label: {cle: valeur}}."""
    import csv
    out = {"Manufacturières": {}, "Électricité": {}, "Extractives": {}}
    with open(IPIEM_FILE, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            p = row["periode"]
            if row.get("manufacturieres"):
                out["Manufacturières"][p] = round(float(row["manufacturieres"]), 1)
            if row.get("electricite"):
                out["Électricité"][p] = round(float(row["electricite"]), 1)
            if row.get("extractives"):
                out["Extractives"][p] = round(float(row["extractives"]), 1)
    return out


def load_ipp():
    """Indice des prix a la production industrielle (IPP, HCP I1418, base 2010), annuel 1998-2021.
    4 secteurs agreges. Cle 'YYYY-07' (mi-annee). Renvoie {label: {cle: valeur}}."""
    j = requests.get("https://bds.hcp.ma/api/v1/indicators/I1418", timeout=25).json()
    secteurs = {"Manufacturières": "758", "Électricité": "759",
                "Extractives": "757", "Eau": "760"}
    out = {lab: {} for lab in secteurs}
    for p in j["periods"]:                       # 'YYYY'
        for lab, mid in secteurs.items():
            c = j["data"].get(f"{mid}_{p}")
            if c and c["value"] not in (None, ""):
                out[lab][f"{p}-07"] = round(_hcp_num(c["value"]), 1)
    return out


def load_directeur():
    """Taux directeur BAM (Historique des decisions du Conseil). CSV date,taux -> serie mensuelle en escalier
    (le taux prevaut jusqu'a la decision suivante), calee jusqu'au mois courant. Cle 'YYYY-MM'."""
    import csv
    from datetime import datetime
    dec_by_ym = {}
    with open(DECISIONS_FILE, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            dec_by_ym[r["date"][:7]] = float(r["taux"])   # derniere decision du mois si plusieurs
    first = min(dec_by_ym)
    now = datetime.now()
    y, m = int(first[:4]), int(first[5:7])
    cur, out = None, {}
    while (y, m) <= (now.year, now.month):
        ym = f"{y:04d}-{m:02d}"
        if ym in dec_by_ym:
            cur = dec_by_ym[ym]
        if cur is not None:
            out[ym] = round(cur, 2)
        m += 1
        if m > 12:
            m, y = 1, y + 1
    return out


def load_marche_travail():
    """Taux de chomage (I4249) et taux d'activite (I4250), agregat National/Ensemble, trimestriel 2006-2025 (HCP, ENE).
    Cle 'YYYY-MM' au mois median du trimestre."""
    mq = {"1": "02", "2": "05", "3": "08", "4": "11"}
    def qserie(code, key):
        j = requests.get(f"https://bds.hcp.ma/api/v1/indicators/{code}", timeout=25).json()
        out = {}
        for p in j["periods"]:                     # 'YYYYTQ'
            c = j["data"].get(f"{key}_{p}")
            if c and c["value"] not in (None, ""):
                y, q = p.split("T")
                out[f"{y}-{mq[q]}"] = round(_hcp_num(c["value"]), 1)
        return out
    return qserie("I4249", "173.176"), qserie("I4250", "181.184")   # chomage, activite (age Ensemble . milieu National)


def load_commerce_ext():
    """Exports (I4183/1370) et imports (I4185/1380), Total, mensuel 2014-2025, source Office des Changes.
    Convertis en milliards de DH. Renvoie (exports, imports, solde commercial)."""
    def total(code, mid):
        j = requests.get(f"https://bds.hcp.ma/api/v1/indicators/{code}", timeout=25).json()
        out = {}
        for p in j["periods"]:                     # 'YYYYMn'
            c = j["data"].get(f"{mid}_{p}")
            if c and c["value"] not in (None, ""):
                y, m = p.split("M")
                out[f"{y}-{int(m):02d}"] = round(_hcp_num(c["value"]) / 1000, 2)   # millions -> milliards
        return out
    exp, imp = total("I4183", "1370"), total("I4185", "1380")
    solde = {k: round(exp[k] - imp[k], 2) for k in exp if k in imp}
    return exp, imp, solde


def load_cereales():
    """Production cerealiere nationale (I3824, Min. Agriculture), par campagne annuelle, en millions de quintaux.
    Region nationale = 4690. Cle 'YYYY-05' (annee de recolte, 2e annee de la campagne)."""
    j = requests.get("https://bds.hcp.ma/api/v1/indicators/I3824", timeout=25).json()
    types = {"Total": "4617", "Blé dur": "4613", "Blé tendre": "4614", "Orge": "4615"}
    out = {lab: {} for lab in types}
    for p in j["periods"]:                          # '2015-2016'
        an2 = p.split("-")[1]
        for lab, cid in types.items():
            c = j["data"].get(f"{cid}.4690_{p}") or j["data"].get(f"{cid}_{p}")   # l'API a retire le code region des cles
            if c and c["value"] not in (None, ""):
                out[lab][f"{an2}-05"] = round(_hcp_num(c["value"]) / 1000, 1)   # milliers -> millions quintaux
    return out


_DEB_MQ = {"T1": "02", "T2": "05", "T3": "08", "T4": "11"}   # trimestre -> mois median
_DEB_LIGNES = {                                # libelle fichier -> cle serie (les 2 formats)
    "Taux global": "global", "Taux débiteur": "global",
    "Comptes débiteurs et crédits de trésorerie": "tresorerie",
    "Crédits à l'équipement": "equipement",
    "Crédits immobiliers": "immobilier",
    "Crédits à la consommation": "consommation",
}


def _load_deb_xlsx():
    """Ancien fichier BAM (xlsx), trimestriel 2010-2017, layout horizontal."""
    df = pd.read_excel(TAUX_DEB_FILE, header=None)
    annees = pd.to_numeric(df.iloc[8, 1:], errors="coerce").ffill()   # 2010 sur T1, propage sur T2-T4
    trims = df.iloc[9, 1:]
    out = {v: {} for v in set(_DEB_LIGNES.values())}
    for i in range(10, df.shape[0]):
        key = _DEB_LIGNES.get(str(df.iloc[i, 0]).strip())
        if not key:
            continue
        for c in range(1, df.shape[1]):
            an, tr = annees.get(c), trims.get(c)
            if pd.isna(an) or pd.isna(tr) or str(tr).strip() not in _DEB_MQ:
                continue
            if pd.notna(df.iloc[i, c]):
                out[key][f"{int(an)}-{_DEB_MQ[str(tr).strip()]}"] = round(float(df.iloc[i, c]), 2)
    return out


def _load_deb_recent(path):
    """Export BAM recent (csv, sep ';'), trimestriel, layout horizontal. Derniere colonne = delta, ignoree."""
    import csv
    with open(path, encoding="utf-8") as f:
        rows = [r for r in csv.reader(f, delimiter=";") if any(x.strip() for x in r)]
    # rows[0]=titre, rows[1]=sous-titre, rows[2]=annees, rows[3]=trimestres, rows[4:]=data
    annees, prev = [], None
    for cell in rows[2]:
        prev = cell.strip() or prev
        annees.append(prev)
    trims = [c.strip() for c in rows[3]]
    out = {v: {} for v in set(_DEB_LIGNES.values())}
    for r in rows[4:]:
        key = _DEB_LIGNES.get(r[0].strip().strip('"'))
        if not key:
            continue
        for c in range(1, len(r)):
            if c >= len(trims) or trims[c] not in _DEB_MQ or not annees[c]:
                continue
            v = _num_fr(r[c])
            if v is not None:
                out[key][f"{annees[c]}-{_DEB_MQ[trims[c]]}"] = round(v, 2)
    return out


def load_taux_debiteurs():
    """Taux debiteurs (enquete trimestrielle BAM). Fusionne l'ancien fichier (2010-2017) et tous les
    exports recents data/Taux_debiteurs_*.csv (chronologie assemblee). Renvoie {cle_serie: {'YYYY-MM': taux}}."""
    out = _load_deb_xlsx()
    for csv_path in sorted(DATADIR.glob("Taux_debiteurs_*.csv")):
        for k, serie in _load_deb_recent(csv_path).items():
            out.setdefault(k, {}).update(serie)          # les exports recents priment sur recouvrement
    return out


# Note affichee sous chaque graphe, specifique a la serie.
NOTES = {
    "directeur": "Taux directeur de Bank Al-Maghrib, le taux auquel elle prête aux banques : c'est l'instrument de la politique monétaire et la variable que le modèle cherche à anticiper. Série en escalier reconstruite depuis l'historique des décisions du Conseil (une réunion par trimestre) ; entre deux décisions, le taux reste inchangé. La décision se lit dans les variations : hausse, baisse, ou statu quo.",
    "real_rate": "Taux d'intérêt réel, calculé (pas une nouvelle source) : taux directeur moins inflation sous-jacente (core). C'est la variable « Taux d'intérêt effectif réel » du bloc Politique monétaire du dispositif de prévision de BAM, qui boucle sur la demande intérieure. Un taux réel négatif ou proche de zéro signifie une politique monétaire accommodante en termes réels, même si le taux nominal semble élevé.",
    "bce": "Taux directeur BCE, niveau en fin de période (décision réelle, pas de 0,25 %). Refi (haut) vs dépôt (bas, devenu le vrai pilote depuis 2014).",
    "fed": "Cible de la Fed en fin de période. Cible unique jusqu'à déc. 2008, puis borne haute de la fourchette.",
    "infl_us": "Inflation US en glissement annuel (variation sur 12 mois de l'IPC).",
    "infl_ze": "Inflation de la zone euro en glissement annuel (indice HICP).",
    "eurusd": "Taux de change EUR/USD (dollars pour 1 euro), moyenne du mois.",
    "brent": "Prix du baril de Brent en dollars, moyenne du mois. Référence de la facture pétrolière marocaine.",
    "food": "Indice FMI des prix alimentaires mondiaux (2016 = 100), moyenne du mois.",
    "gepu": "Indice mondial d'incertitude de politique économique (GEPU), moyenne du mois. Proxy du critère « incertitude internationale » de BAM.",
    "monia": "Taux interbancaire marocain au jour le jour, moyenne du mois. Il reste collé au taux directeur BAM ; ses écarts signalent des tensions de liquidité.",
    "inflation": "Inflation marocaine en glissement annuel. Globale (tout le panier) vs sous-jacente (hors alimentaire et énergie volatils = la tendance de fond).",
    "pib": "Croissance du PIB réel marocain en glissement annuel (volume chaîné, corrigé des variations saisonnières).",
    "output_gap": "Écart entre PIB observé et potentiel, estimé par les 3 méthodes de BAM (HP, fonction de production, semi-structurel). Estimation, pas mesure : fiez-vous au signe et à la direction, pas au niveau exact ; les derniers points sont incertains (biais de fin d'échantillon).",
    "output_gap_q": "Output gap trimestriel par filtre HP (λ=1600) sur le PIB réel. Plus réactif que la version annuelle, mais fortement révisé sur les tout derniers trimestres.",
    "ipai": "Indice des prix des actifs immobiliers (base 100 = T1 2006). Global vs résidentiel. Quasi plat sur 20 ans → prix réels en baisse.",
    "m3": "Agrégats monétaires M1/M2/M3 en milliards de dirhams (annuel). M3 (masse monétaire large) est le plus suivi ; une croissance excessive précède l'inflation à moyen terme.",
    "capi": "Capitalisation boursière totale de la Bourse de Casablanca (annuel, milliards DH). Valeur du marché actions et canal d'effet de richesse.",
    "depots": "Taux moyen pondéré des dépôts à terme (comptes et bons de caisse) à 6 et 12 mois, mensuel. Taux créditeurs offerts aux épargnants ; ils suivent le taux directeur BAM avec retard et mesurent la transmission de la politique monétaire au passif des banques.",
    "debiteurs": "Taux débiteurs (enquête trimestrielle BAM) : le taux que les banques facturent sur les nouveaux crédits, taux global et par usage (trésorerie, équipement, immobilier, consommation). Cœur de la transmission de la politique monétaire à l'économie réelle. Couverture trimestrielle continue 2010 à 2026 (plusieurs exports BAM assemblés).",
    "icm": "Indice de Confiance des Ménages (HCP, enquête nationale de conjoncture). Moyenne des soldes d'opinion des ménages sur leur niveau de vie, leurs finances, le chômage et l'opportunité d'achat. Échelle 0 à 200, où 100 = neutre : en dessous, le pessimisme domine. Source : fichier de données HCP (depuis 2008) prolongé par les communiqués trimestriels.",
    "travail": "Taux de chômage et taux d'activité au niveau national, ensemble des âges (HCP, Enquête Nationale sur l'Emploi), trimestriel. Le taux d'activité est la part de la population en âge de travailler qui est active (occupée ou au chômage) ; il baisse structurellement au Maroc. Le chômage est fortement saisonnier et sensible aux campagnes agricoles.",
    "commerce": "Exportations, importations et solde commercial (biens uniquement), mensuel, en milliards de dirhams (source Office des Changes via API HCP). C'est la balance commerciale, principale composante des comptes extérieurs. Le solde est structurellement déficitaire ; il ne couvre pas les services, transferts MRE et flux financiers de la balance des paiements complète.",
    "cereales": "Production céréalière nationale par campagne agricole (Ministère de l'Agriculture via API HCP), en millions de quintaux. Total et par type (blé tendre, blé dur, orge). Extrêmement volatile selon la pluviométrie : une mauvaise campagne fait plonger la croissance du PIB agricole, donc du PIB global. La composante hors céréalière n'est pas publiée séparément.",
    "tuc": "Taux d'utilisation des capacités de production dans l'industrie (enquête mensuelle de conjoncture BAM), mensuel. Part des capacités effectivement utilisées : plus il est haut, plus l'appareil productif tourne à plein. Baromètre d'activité réelle très suivi, proxy des tensions sur l'offre et de l'écart de production.",
    "conj_ind": "Soldes d'opinion de l'enquête mensuelle de conjoncture BAM (industrie, branche Global). Un solde = % d'entreprises signalant une hausse moins % signalant une baisse : positif = expansion, négatif = contraction. Production, ventes et carnets de commandes mesurent l'activité ; les prix des produits finis sont un signal avancé d'inflation côté offre.",
    "ipp": "Indice des prix à la production industrielle, énergétique et minière (IPP, HCP, base 100 = 2010), annuel, par secteur. Mesure le prix de sortie d'usine, un signal d'inflation en amont (les prix producteurs précèdent souvent les prix à la consommation). Série disponible de 1998 à 2021 sur cette base ; pour un suivi frais et mensuel, voir l'IPP base 2018 (mensuel, jusqu'en 2026) non intégré ici.",
    "ipiem": "Indice de la production industrielle, énergétique et minière (IPIEM, HCP, base 100 = 2015), trimestriel, par secteur (manufacturières, électricité, extractives). Mesure le VOLUME produit, pas les prix. Assemblé à partir des notes trimestrielles HCP ; couverture continue T1 2020 à T3 2025. À ne pas confondre avec l'IPP (prix). Baromètre d'activité industrielle réelle, utile pour lire le cycle et l'écart de production.",
    "finances": "Recettes et dépenses ordinaires du Trésor (source Ministère des Finances), annuel en milliards de DH. Les recettes ordinaires (fiscales + non fiscales) financent le fonctionnement de l'État ; leur écart avec les dépenses donne le solde ordinaire. Série 2006-2023 assemblée depuis les annuaires HCP, 2024 et 2025 tirés du bulletin réalisé de la TGR (le 2024 provisoire des annuaires a été corrigé par le réalisé).",
    "deficit": "Déficit budgétaire global du Trésor et charge de la dette (intérêts), annuel en milliards de DH. Le déficit global inclut les dépenses d'investissement et les comptes spéciaux, il ne se résume donc pas à recettes moins dépenses ordinaires. C'est l'indicateur clé du besoin d'emprunt de l'État. Source : annuaires HCP (2006-2023) et bulletin réalisé de la TGR (2024-2025).",
}


def _hcp(code):
    return requests.get(f"https://bds.hcp.ma/api/v1/indicators/{code}", timeout=20).json()


def _hcp_annual_series(j, mid, div=1.0, dec=1):
    """Extrait une modalite d'un indicateur HCP annuel -> {'AAAA-07': valeur} (mid-year)."""
    out = {}
    for p in j["periods"]:                       # p = 'AAAA'
        cell = j["data"].get(f"{mid}_{p}")
        if cell and cell["value"] not in (None, ""):
            v = float(str(cell["value"]).replace("\xa0", "").replace(",", ".")) / div
            out[f"{p}-07"] = round(v, dec)
    return out


def load_hcp_aggregates():
    """Agregats monetaires M1/M2/M3 (HCP I1450, source BAM), annuel, en milliards de DH."""
    j = _hcp("I1450")
    return (_hcp_annual_series(j, 1432, 1000, 0),   # M1
            _hcp_annual_series(j, 1434, 1000, 0),   # M2
            _hcp_annual_series(j, 1436, 1000, 0))   # M3


def load_hcp_market_cap():
    """Capitalisation boursiere totale (HCP I1887, Bourse de Casablanca), annuel, milliards de DH."""
    return _hcp_annual_series(_hcp("I1887"), 1496, 1000, 0)


def build_data():
    data = {}
    for sid, nom, section, groupe, unite, dec, agg, courbes in CONFIG:
        lignes = []
        for label, fids, units, couleur in courbes:
            pts = stitch(fids, units, agg)
            lignes.append({"label": label, "color": couleur, "points": pts})
            print(f"{nom:<30} {label:<12} {len(pts)} mois  ({'+'.join(fids)}, {agg})")
        data[sid] = {"name": nom, "section": section, "group": groupe, "unit": unite,
                     "decimals": dec, "agg": agg, "freq": "M", "lines": lignes}

    # --- Cible : taux directeur / decisions BAM ---
    directeur = load_directeur()
    data["directeur"] = {"name": "Taux directeur BAM (décisions du Conseil)", "section": "Décision de politique monétaire",
                         "group": "Cible", "unit": "%", "decimals": 2, "agg": "eop", "freq": "M",
                         "lines": [{"label": "Taux directeur", "color": BLEU, "points": directeur}],
                         "last_decision": _last_decision_date()}
    print(f"{'Taux directeur BAM':<30} {'directeur':<12} {len(directeur)} mois  (Historique des décisions BAM)")

    # --- Sources nationales (fichiers locaux BAM) ---
    monia = load_monia()
    data["monia"] = {"name": "MONIA (interbancaire j/j)", "section": "Sources nationales",
                     "group": "Marché monétaire", "unit": "%", "decimals": 2, "agg": "avg", "freq": "M",
                     "lines": [{"label": "MONIA", "color": BLEU, "points": monia}]}
    print(f"{'MONIA (interbancaire)':<30} {'MONIA':<12} {len(monia)} mois  (fichier BAM, avg)")

    glob, core = load_inflation_bam()
    data["inflation"] = {"name": "Inflation globale & sous-jacente", "section": "Données économiques nationales",
                         "group": "Prix", "unit": "% sur 12 mois", "decimals": 2, "agg": "avg", "freq": "M",
                         "lines": [{"label": "Inflation globale", "color": BLEU, "points": glob},
                                   {"label": "Sous-jacente (core)", "color": ORANGE, "points": core}]}
    print(f"{'Inflation globale + core':<30} {'2 series':<12} {len(glob)}/{len(core)} mois  (fichier BAM, avg)")

    # --- Taux d'interet reel effectif : directeur - inflation core, calcule (pas une nouvelle source) ---
    real_rate = {k: round(directeur[k] - core[k], 2) for k in directeur if k in core}
    data["real_rate"] = {"name": "Taux d'intérêt réel (directeur - core)", "section": "Décision de politique monétaire",
                         "group": "Cible", "unit": "%", "decimals": 2, "agg": "avg", "freq": "M",
                         "lines": [{"label": "Taux réel", "color": VERT, "points": real_rate}]}
    print(f"{'Taux dinteret reel':<30} {'real_rate':<12} {len(real_rate)} mois  (calcule : directeur - core)")

    pib = load_hcp_pib()
    data["pib"] = {"name": "Croissance du PIB (g.a.)", "section": "Données économiques nationales",
                   "group": "Comptes nationaux", "unit": "% sur un an", "decimals": 1, "agg": "avg", "freq": "Q",
                   "lines": [{"label": "PIB réel (volume, CVS)", "color": BLEU, "points": pib}]}
    print(f"{'Croissance PIB (HCP)':<30} {'PIB':<12} {len(pib)} trim.  (API HCP I4276, g.a.)")

    hp, fdp, mss = load_output_gap()
    data["output_gap"] = {"name": "Output gap (3 méthodes)", "section": "Données économiques nationales",
                          "group": "Comptes nationaux", "unit": "% du PIB potentiel", "decimals": 1, "agg": "avg", "freq": "A",
                          "lines": [{"label": "Filtre HP", "color": BLEU, "points": hp},
                                    {"label": "Fonction de production", "color": ORANGE, "points": fdp},
                                    {"label": "Semi-structurel", "color": VERT, "points": mss}]}
    print(f"{'Output gap construit':<30} {'3 series':<12} {len(hp)}/{len(fdp)}/{len(mss)} ans  (HP + FDP + semi-structurel)")

    ipai_g, ipai_r = load_ipai()
    data["ipai"] = {"name": "Prix des actifs immobiliers (IPAI)", "section": "Données économiques nationales",
                    "group": "Marché immobilier", "unit": "indice (T1 2006 = 100)", "decimals": 1, "agg": "avg", "freq": "Q",
                    "lines": [{"label": "IPAI global", "color": BLEU, "points": ipai_g},
                              {"label": "Résidentiel", "color": ORANGE, "points": ipai_r}]}
    print(f"{'IPAI immobilier':<30} {'2 series':<12} {len(ipai_g)} trim.  (fichier BAM/ANCFCC)")

    gapq = load_output_gap_q()
    data["output_gap_q"] = {"name": "Output gap trimestriel (HP)", "section": "Données économiques nationales",
                            "group": "Comptes nationaux", "unit": "% du PIB potentiel", "decimals": 1, "agg": "avg", "freq": "Q",
                            "lines": [{"label": "HP trimestriel (λ=1600)", "color": BLEU, "points": gapq}]}
    print(f"{'Output gap trimestriel':<30} {'HP':<12} {len(gapq)} trim.  (I4276, lambda=1600)")

    m1, m2, m3 = load_hcp_aggregates()
    data["m3"] = {"name": "Agrégats monétaires (M1, M2, M3)", "section": "Données monétaires et financières nationales",
                  "group": "Statistiques monétaires", "unit": "milliards DH", "decimals": 0, "agg": "avg", "freq": "A",
                  "lines": [{"label": "M3", "color": VERT, "points": m3},
                            {"label": "M2", "color": ORANGE, "points": m2},
                            {"label": "M1", "color": BLEU, "points": m1}]}
    print(f"{'Agrégats M1/M2/M3 (HCP)':<30} {'3 series':<12} {len(m3)} ans  (API HCP I1450)")

    capi = load_hcp_market_cap()
    data["capi"] = {"name": "Capitalisation boursière (total)", "section": "Données monétaires et financières nationales",
                    "group": "Marchés des capitaux", "unit": "milliards DH", "decimals": 0, "agg": "avg", "freq": "A",
                    "lines": [{"label": "Capitalisation", "color": BLEU, "points": capi}]}
    print(f"{'Capitalisation boursière (HCP)':<30} {'total':<12} {len(capi)} ans  (API HCP I1887)")

    d6, d12 = load_depots()
    data["depots"] = {"name": "Taux des dépôts à terme (6 et 12 mois)", "section": "Données monétaires et financières nationales",
                      "group": "Taux créditeurs", "unit": "%", "decimals": 2, "agg": "avg", "freq": "M",
                      "lines": [{"label": "Dépôts à 12 mois", "color": BLEU, "points": d12},
                                {"label": "Dépôts à 6 mois", "color": ORANGE, "points": d6}]}
    print(f"{'Dépôts à terme (BAM)':<30} {'2 series':<12} {len(d6)}/{len(d12)} mois  (fichier BAM, avg)")

    td = load_taux_debiteurs()
    data["debiteurs"] = {"name": "Taux débiteurs (par type de crédit)", "section": "Données monétaires et financières nationales",
                         "group": "Taux débiteurs", "unit": "%", "decimals": 2, "agg": "avg", "freq": "Q",
                         "lines": [{"label": "Taux global", "color": BLEU, "points": td["global"]},
                                   {"label": "Trésorerie", "color": ORANGE, "points": td["tresorerie"]},
                                   {"label": "Équipement", "color": VERT, "points": td["equipement"]},
                                   {"label": "Immobilier", "color": VIOLET, "points": td["immobilier"]},
                                   {"label": "Consommation", "color": ROUGE, "points": td["consommation"]}]}
    print(f"{'Taux débiteurs (BAM)':<30} {'5 series':<12} {len(td['global'])} trim.  (enquête trim. BAM, 2010-2026 continu)")

    icm = load_icm()
    data["icm"] = {"name": "Confiance des ménages (ICM)", "section": "Données économiques nationales",
                   "group": "Enquêtes de conjoncture", "unit": "indice (100 = neutre)", "decimals": 1, "agg": "avg", "freq": "Q",
                   "lines": [{"label": "ICM", "color": BLEU, "points": icm}]}
    print(f"{'Confiance ménages (ICM)':<30} {'ICM':<12} {len(icm)} trim.  (fichier HCP + notes trim.)")

    chom, act = load_marche_travail()
    data["travail"] = {"name": "Marché du travail (chômage & activité)", "section": "Données économiques nationales",
                       "group": "Marché du travail", "unit": "% de la population", "decimals": 1, "agg": "avg", "freq": "Q",
                       "lines": [{"label": "Taux de chômage", "color": ROUGE, "points": chom},
                                 {"label": "Taux d'activité", "color": BLEU, "points": act}]}
    print(f"{'Marché du travail (HCP)':<30} {'2 series':<12} {len(chom)} trim.  (API HCP I4249/I4250)")

    exp, imp, solde = load_commerce_ext()
    data["commerce"] = {"name": "Commerce extérieur (biens)", "section": "Données économiques nationales",
                        "group": "Comptes extérieurs", "unit": "milliards DH / mois", "decimals": 1, "agg": "avg", "freq": "M",
                        "lines": [{"label": "Solde commercial", "color": ROUGE, "points": solde},
                                  {"label": "Exportations", "color": VERT, "points": exp},
                                  {"label": "Importations", "color": ORANGE, "points": imp}]}
    print(f"{'Commerce extérieur (HCP)':<30} {'3 series':<12} {len(exp)} mois  (API HCP I4183/I4185, Office des Changes)")

    cer = load_cereales()
    data["cereales"] = {"name": "Production céréalière", "section": "Données économiques nationales",
                        "group": "Agriculture", "unit": "millions de quintaux", "decimals": 1, "agg": "avg", "freq": "A",
                        "lines": [{"label": "Total céréales", "color": BLEU, "points": cer["Total"]},
                                  {"label": "Blé tendre", "color": ORANGE, "points": cer["Blé tendre"]},
                                  {"label": "Blé dur", "color": VERT, "points": cer["Blé dur"]},
                                  {"label": "Orge", "color": ROUGE, "points": cer["Orge"]}]}
    print(f"{'Production céréalière (HCP)':<30} {'4 series':<12} {len(cer['Total'])} camp.  (API HCP I3824, Min. Agriculture)")

    tuc, soldes = load_emc()
    data["tuc"] = {"name": "Taux d'utilisation des capacités (TUC)", "section": "Données économiques nationales",
                   "group": "Conjoncture industrielle", "unit": "% des capacités", "decimals": 1, "agg": "avg", "freq": "M",
                   "lines": [{"label": "TUC industrie", "color": BLEU, "points": tuc}]}
    print(f"{'TUC industrie (BAM EMC)':<30} {'TUC':<12} {len(tuc)} mois  (fichier BAM EMC)")

    data["conj_ind"] = {"name": "Conjoncture industrielle (soldes d'opinion)", "section": "Données économiques nationales",
                        "group": "Conjoncture industrielle", "unit": "solde d'opinion", "decimals": 1, "agg": "avg", "freq": "M",
                        "lines": [{"label": "Production", "color": BLEU, "points": soldes["prod"]},
                                  {"label": "Ventes", "color": ORANGE, "points": soldes["ventes"]},
                                  {"label": "Carnets de commandes", "color": VERT, "points": soldes["cmd"]},
                                  {"label": "Prix des produits finis", "color": ROUGE, "points": soldes["prix"]}]}
    print(f"{'Conjoncture industrielle (EMC)':<30} {'4 series':<12} {len(soldes['prod'])} mois  (fichier BAM EMC, soldes)")

    ipp = load_ipp()
    data["ipp"] = {"name": "Prix à la production industrielle (IPP)", "section": "Données économiques nationales",
                   "group": "Prix", "unit": "indice (base 100 = 2010)", "decimals": 1, "agg": "avg", "freq": "A",
                   "lines": [{"label": "Manufacturières", "color": BLEU, "points": ipp["Manufacturières"]},
                             {"label": "Électricité", "color": ORANGE, "points": ipp["Électricité"]},
                             {"label": "Extractives", "color": VERT, "points": ipp["Extractives"]},
                             {"label": "Eau", "color": ROUGE, "points": ipp["Eau"]}]}
    print(f"{'IPP prix production (HCP)':<30} {'4 series':<12} {len(ipp['Manufacturières'])} ans  (API HCP I1418, base 2010)")

    ipiem = load_ipiem()
    data["ipiem"] = {"name": "Production industrielle (IPIEM, volume)", "section": "Données économiques nationales",
                     "group": "Conjoncture industrielle", "unit": "indice (base 100 = 2015)", "decimals": 1, "agg": "avg", "freq": "Q",
                     "lines": [{"label": "Manufacturières", "color": BLEU, "points": ipiem["Manufacturières"]},
                               {"label": "Électricité", "color": ORANGE, "points": ipiem["Électricité"]},
                               {"label": "Extractives", "color": VERT, "points": ipiem["Extractives"]}]}
    print(f"{'IPIEM production (HCP)':<30} {'3 series':<12} {len(ipiem['Manufacturières'])} trim.  (notes HCP, base 2015)")

    fp = load_finances_publiques()
    data["finances"] = {"name": "Finances publiques (recettes & dépenses)", "section": "Données économiques nationales",
                        "group": "Finances publiques", "unit": "milliards DH / an", "decimals": 1, "agg": "avg", "freq": "A",
                        "lines": [{"label": "Recettes ordinaires", "color": VERT, "points": fp["recettes"]},
                                  {"label": "Dépenses ordinaires", "color": ORANGE, "points": fp["depenses"]}]}
    print(f"{'Finances publiques (HCP)':<30} {'2 series':<12} {len(fp['recettes'])} ans  (annuaires HCP + TGR, 2006-2025)")

    data["deficit"] = {"name": "Déficit du Trésor & charge de la dette", "section": "Données économiques nationales",
                       "group": "Finances publiques", "unit": "milliards DH / an", "decimals": 1, "agg": "avg", "freq": "A",
                       "lines": [{"label": "Déficit budgétaire global", "color": ROUGE, "points": fp["deficit"]},
                                 {"label": "Charge de la dette (intérêts)", "color": BLEU, "points": fp["dette"]}]}
    print(f"{'Déficit Trésor (HCP)':<30} {'2 series':<12} {len(fp['deficit'])} ans  (annuaires HCP + TGR, 2006-2025)")

    for k in data:
        data[k]["note"] = NOTES.get(k, "Survole la courbe pour lire la date et la valeur exacte.")
        # Stats descriptives calculees sur la courbe la plus longue (frequence native).
        main = max(data[k]["lines"], key=lambda L: len(L["points"]))
        st = compute_stats(main["points"])
        if st is not None:
            st["main_label"] = main["label"] if len(data[k]["lines"]) > 1 else None
        data[k]["stats"] = st
        data[k]["narrative"] = NARRATIVES.get(k, "")
    return data


# Dispositif informationnel BAM : 3 grandes categories -> rubriques (chacune sa source).
# "ids" = datasets deja disponibles (voir DATA). Rubrique sans ids = a collecter (placeholder).
TAXONOMY = [
    {"section": "Décision de politique monétaire (la cible)", "topics": [
        {"name": "Taux directeur et décisions du Conseil",
         "source": "Bank Al-Maghrib · Historique des décisions de politique monétaire", "ids": ["directeur"]},
        {"name": "Taux d'intérêt réel (calculé)",
         "source": "Calculé : taux directeur BAM - inflation sous-jacente (variable du dispositif de prévision de BAM)", "ids": ["real_rate"]},
    ]},
    {"section": "Environnement international", "topics": [
        {"name": "Environnement international (croissance, emploi, inflation, marchés financiers, matières premières, décisions des banques centrales)",
         "source": "Réseau GPMN · FMI · Banque Mondiale · BRI · OCDE · FED · BCE · BoE",
         "ids": ["bce", "fed", "infl_us", "infl_ze", "eurusd", "brent", "food", "gepu"]},
    ]},
    {"section": "Données monétaires et financières nationales", "topics": [
        {"name": "Statistiques monétaires (agrégats, crédit, dépôts)",
         "source": "Bank Al-Maghrib (via API HCP, I1450)", "ids": ["m3"]},
        {"name": "Marchés monétaires et de change (taux, TMP, change, adjudications)",
         "source": "BAM", "ids": ["monia"]},
        {"name": "Marchés des capitaux",
         "source": "Bourse de Casablanca (via API HCP, I1887)", "ids": ["capi"]},
        {"name": "Taux créditeurs (dépôts à terme 6 et 12 mois)",
         "source": "Bank Al-Maghrib (taux moyen pondéré des comptes et bons de caisse)", "ids": ["depots"]},
        {"name": "Taux débiteurs (par type de crédit)",
         "source": "Enquête trimestrielle BAM sur les taux débiteurs (2010-2026, continu)", "ids": ["debiteurs"]},
        {"name": "Conditions d'octroi du crédit bancaire",
         "source": "Enquête trimestrielle BAM auprès du système bancaire", "ids": []},
    ]},
    {"section": "Données économiques nationales", "topics": [
        {"name": "Activité, climat des affaires et coûts de production (industrie)",
         "source": "Enquête mensuelle de conjoncture BAM (soldes d'opinion + TUC, fichier de séries)", "ids": ["tuc", "conj_ind"]},
        {"name": "Anticipations d'inflation",
         "source": "Enquête trimestrielle BAM auprès des experts du système financier", "ids": []},
        {"name": "Confiance des ménages (ICM)",
         "source": "HCP · Enquête nationale de conjoncture auprès des ménages", "ids": ["icm"]},
        {"name": "Marché immobilier (transactions, prix, indice IPAI)",
         "source": "ANCFCC (Conservation Foncière) · Bank Al-Maghrib", "ids": ["ipai"]},
        {"name": "Comptes nationaux (croissance, PIB, investissement, consommation)",
         "source": "HCP · Direction de la comptabilité nationale (API BDS, I4276)", "ids": ["pib"]},
        {"name": "Output gap (construit, 3 méthodes de BAM)",
         "source": "Construit : filtre HP + fonction de production + semi-structurel · données FMI/WEO & HCP · méthode Chafik/BAM 2017", "ids": ["output_gap", "output_gap_q"]},
        {"name": "Marché du travail (emploi, chômage, taux d'activité)",
         "source": "HCP · Enquête Nationale sur l'Emploi (API BDS, I4249/I4250)", "ids": ["travail"]},
        {"name": "Prix à la consommation, inflation globale, prix à la production",
         "source": "HCP (inflation globale, IPP) · Bank Al-Maghrib (inflation sous-jacente)", "ids": ["inflation", "ipp"]},
        {"name": "Production industrielle, énergétique et minière (IPIEM, volume)",
         "source": "HCP · notes trimestrielles IPIEM base 2015 (assemblées, T1 2020 à T3 2025)", "ids": ["ipiem"]},
        {"name": "Finances publiques et loi de finances",
         "source": "HCP · Annuaires statistiques (2006-2023) + TGR bulletin réalisé (2024-2025) · source Ministère des Finances", "ids": ["finances", "deficit"]},
        {"name": "Pluviométrie et couvert végétal (production céréalière)",
         "source": "Direction de la Météorologie Nationale · Centre Royal de Télédétection Spatiale", "ids": []},
        {"name": "Production agricole (céréalière et hors céréalière)",
         "source": "Ministère de l'Agriculture (céréalière via API HCP, I3824) · hors céréalière non publiée séparément", "ids": ["cereales"]},
        {"name": "Comptes extérieurs (balance des paiements)",
         "source": "Office des Changes (biens, via API HCP I4183/I4185) · balance des paiements complète non couverte", "ids": ["commerce"]},
    ]},
]


HTML = r"""<!doctype html>
<html lang="fr" id="htmlroot">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>BMCE Capital Markets IP</title>
<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'%3E%3Crect width='32' height='32' rx='7' fill='%2300294D'/%3E%3Ctext x='16' y='21' font-family='Arial,sans-serif' font-size='14' font-weight='bold' fill='white' text-anchor='middle'%3EIP%3C/text%3E%3C/svg%3E">
<meta name="theme-color" content="#00294D">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Bricolage+Grotesque:opsz,wght@12..96,500..800&family=Lato:wght@400;700;900&display=swap" rel="stylesheet">
<meta name="description" content="BMCE Capital Markets IP, an internship project on the rates desk: morning note, curve and rich/cheap, Treasury auctions, bond pricer, and a model of Bank Al-Maghrib's rate decisions. Not an official BMCE Capital publication.">
<style>
  :root{
    --bg:#F3F6FA; --panel:#FFFFFF; --ink:#00294D; --muted:#5E7189; --line:#DCE4EC;
    --accent:#0079C9; --accent-soft:#E4F2FC; --blue:#0092EF; --navy:#00294D; --hike:#E8661F; --hl:#BFE3FB;
    --display:"Bricolage Grotesque","Lato",system-ui,sans-serif;
    --body:"Lato",system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;
    --pt:clamp(84px,9vw,116px);
    --logo-white:url("data:image/png;base64,__LOGO_W__"); --logo-dark:url("data:image/png;base64,__LOGO_D__");
  }
  @media (prefers-color-scheme: dark){
    :root{ --bg:#00172D; --panel:#00294D; --ink:#EAF3FB; --muted:#93A9BF; --line:#123C63;
           --accent:#3AA9F5; --accent-soft:#0A3A66; --navy:#001F3A; --hike:#FF8A4C; --hl:#BFE3FB; }
  }
  *{ box-sizing:border-box; }
  body{ margin:0; font-family:var(--body); background:var(--bg); color:var(--ink); }
  #source{ color:var(--muted); font-size:11.5px; margin-top:5px; }
  /* Accueil : la mission / l'exercice */
  .page{ display:none; max-width:860px; }
  .page .m-kicker{ font-size:11px; font-weight:700; letter-spacing:.14em; text-transform:uppercase;
        color:var(--accent); margin:18px 0 10px; }
  .page .m-title{ font-size:27px; line-height:1.2; margin:0 0 12px; color:var(--ink); }
  .page .m-lead{ font-size:15px; line-height:1.6; color:var(--muted); margin:0 0 26px; max-width:680px; }
  .page .m-steps{ display:grid; grid-template-columns:repeat(3,1fr); gap:16px; margin-bottom:24px; }
  .page .m-step{ background:var(--panel); border:1px solid var(--line); border-radius:14px; padding:18px 18px 16px; }
  .page .m-num{ display:inline-block; font-size:13px; font-weight:800; color:var(--accent);
        background:var(--accent-soft); border-radius:7px; padding:3px 9px; margin-bottom:10px; }
  .page .m-step b{ display:block; font-size:15px; color:var(--ink); margin-bottom:6px; }
  .page .m-step p{ font-size:13px; line-height:1.55; color:var(--muted); margin:0; }
  .page .m-source{ background:var(--accent-soft); border-left:3px solid var(--accent);
        border-radius:0 12px 12px 0; padding:16px 18px; margin-bottom:18px; }
  .page .m-source-hd{ font-size:11px; font-weight:700; letter-spacing:.1em; text-transform:uppercase;
        color:var(--accent); margin-bottom:6px; }
  .page .m-source p{ font-size:13.5px; line-height:1.6; color:var(--ink); margin:0 0 8px; }
  .page .m-source p:last-child{ margin-bottom:0; }
  .page .m-source b, .page .m-step b b{ color:var(--ink); }
  .page .m-doc{ display:flex; align-items:center; gap:14px; text-decoration:none;
        background:var(--panel); border:1.5px solid var(--accent); border-radius:14px;
        padding:14px 18px; margin-bottom:22px; transition:box-shadow .15s, transform .1s; }
  .page .m-doc:hover{ box-shadow:0 4px 16px rgba(37,99,168,.18); transform:translateY(-1px); }
  .page .m-doc-ico{ flex:0 0 auto; font-size:12px; font-weight:800; letter-spacing:.05em;
        color:#fff; background:var(--accent); border-radius:8px; padding:9px 11px; }
  .page .m-doc-txt{ flex:1; display:flex; flex-direction:column; gap:2px; }
  .page .m-doc-txt b{ font-size:14.5px; color:var(--ink); }
  .page .m-doc-txt span{ font-size:12.5px; color:var(--muted); }
  .page .m-doc-cta{ flex:0 0 auto; font-size:13px; font-weight:700; color:var(--accent); }
  .page .m-notes{ border-top:1px solid var(--line); padding-top:16px; margin-bottom:18px; }
  .page .m-notes-hd{ font-size:11px; font-weight:700; letter-spacing:.1em; text-transform:uppercase;
        color:var(--muted); margin-bottom:10px; }
  .page .m-notes ul{ margin:0; padding-left:18px; }
  .page .m-notes li{ font-size:13px; line-height:1.6; color:var(--ink); margin-bottom:10px; }
  .page .m-notes li b{ color:var(--ink); }
  .page .m-notes a{ color:var(--accent); }
  .page .m-hint{ font-size:12.5px; color:var(--muted); font-style:italic; margin:0; }
  .page .m-badges{ display:flex; flex-wrap:wrap; gap:8px; margin:4px 0 22px; }
  .page .m-badge{ font-size:12px; font-weight:600; color:var(--ink); background:var(--accent-soft);
        border-radius:20px; padding:5px 12px; }
  .page .m-cta{ display:inline-flex; align-items:center; gap:8px; background:var(--accent); color:#fff;
        text-decoration:none; font-size:13.5px; font-weight:700; border-radius:10px; padding:11px 18px;
        margin:4px 0 24px; }
  .page .m-cta:hover{ opacity:.92; }
  @media (max-width:760px){ .page .m-steps{ grid-template-columns:1fr; } }
  /* Page theorie du modele */
  #theory{ max-width:900px; }
  .th-toc{ display:flex; flex-wrap:wrap; gap:7px; margin:0 0 6px; }
  .th-chip{ font:inherit; font-size:12px; font-weight:600; color:var(--ink); background:var(--accent-soft);
        border:1px solid transparent; border-radius:20px; padding:6px 12px; cursor:pointer; }
  .th-chip:hover{ border-color:var(--accent); color:var(--accent); }
  .th-sec{ margin-top:38px; scroll-margin-top:14px; }
  .th-sec h3{ font-size:19px; margin:0 0 12px; padding-bottom:9px; border-bottom:1px solid var(--line); color:var(--ink); }
  .th-sec h4{ font-size:14.5px; margin:22px 0 7px; color:var(--ink); }
  .th-sec p{ font-size:13.8px; line-height:1.75; color:var(--ink); margin:0 0 11px; max-width:780px; }
  .th-sec ul, .th-sec ol{ margin:0 0 12px; padding-left:20px; }
  .th-sec li{ font-size:13.6px; line-height:1.7; color:var(--ink); margin-bottom:7px; max-width:780px; }
  .th-eq{ background:var(--panel); border:1px solid var(--line); border-left:3px solid var(--accent); border-radius:8px;
        padding:12px 16px; margin:12px 0 14px; font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;
        font-size:13px; line-height:1.9; overflow-x:auto; white-space:pre; color:var(--ink); }
  .th-sym{ display:grid; grid-template-columns:minmax(90px,max-content) 1fr; gap:6px 16px; margin:8px 0 14px;
        padding:12px 16px; background:var(--accent-soft); border-radius:10px; }
  .th-sym dt{ font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace; font-size:13px; font-weight:700; color:var(--accent); }
  .th-sym dd{ margin:0; font-size:13px; line-height:1.55; color:var(--ink); }
  .th-call{ border-radius:10px; padding:12px 16px; margin:14px 0; border:1px solid var(--line); border-left-width:4px; background:var(--panel); }
  .th-call > b{ display:block; font-size:12px; letter-spacing:.06em; text-transform:uppercase; margin-bottom:4px; }
  .th-call p{ margin:0; font-size:13.4px; line-height:1.65; }
  .th-warn{ border-left-color:#c2410c; } .th-warn > b{ color:#c2410c; }
  .th-key{ border-left-color:var(--accent); } .th-key > b{ color:var(--accent); }
  .th-note{ border-left-color:var(--muted); } .th-note > b{ color:var(--muted); }
  .th-tbl{ overflow-x:auto; border:1px solid var(--line); border-radius:10px; margin:10px 0 16px; }
  .th-tbl table{ width:100%; border-collapse:collapse; font-size:12.8px; }
  .th-tbl th, .th-tbl td{ padding:8px 12px; text-align:left; vertical-align:top; border-bottom:1px solid var(--line); line-height:1.5; }
  .th-tbl thead th{ background:var(--panel); color:var(--muted); font-weight:600; }
  .th-tbl tbody tr:last-child td{ border-bottom:none; }
  .th-sec p.th-small{ font-size:12px; color:var(--muted); font-style:italic; }
  @media (max-width:760px){ .th-sym{ grid-template-columns:1fr; } }
  /* Page correlation : classement + nuage de points */
  #correlation{ max-width:960px; }
  .ct-wrap{ overflow-x:auto; border:1px solid var(--line); border-radius:12px; margin:6px 0 22px; }
  table.ct{ width:100%; border-collapse:collapse; font-size:13px; }
  table.ct th, table.ct td{ padding:9px 12px; text-align:right; white-space:nowrap; }
  table.ct th:first-child, table.ct td:first-child,
  table.ct th:nth-child(2), table.ct td:nth-child(2){ text-align:left; }
  table.ct thead th{ background:var(--panel); color:var(--muted); font-weight:600; border-bottom:1px solid var(--line); }
  table.ct tbody tr{ cursor:pointer; transition:background .1s; }
  table.ct tbody tr:nth-child(even){ background:var(--accent-soft); }
  table.ct tbody tr:hover{ background:var(--accent-soft); }
  table.ct tbody tr.on{ outline:2px solid var(--accent); outline-offset:-2px; }
  table.ct td.ct-rank{ color:var(--muted); font-weight:700; }
  table.ct td.ct-name{ font-weight:600; color:var(--ink); }
  table.ct td.ct-r{ font-weight:800; color:var(--accent); }
  .scat-card{ background:var(--panel); border:1px solid var(--line); border-radius:14px; padding:16px 8px 8px; margin-bottom:20px; }
  .scat-hd{ display:flex; align-items:baseline; justify-content:space-between; gap:12px; padding:0 12px 10px; flex-wrap:wrap; }
  .scat-hd h3{ margin:0; font-size:15px; color:var(--ink); }
  .scat-hd .scat-r{ font-size:13px; font-weight:700; color:var(--accent); }
  .scat-legend{ display:flex; gap:16px; padding:0 14px 12px; font-size:12px; color:var(--muted); flex-wrap:wrap; }
  .scat-legend span{ display:inline-flex; align-items:center; gap:6px; }
  .scat-legend i{ width:9px; height:9px; border-radius:50%; display:inline-block; }
  /* Définition (avant le graphe) */
  #definition{ background:var(--accent-soft); border-radius:12px; padding:4px 18px 14px; margin:16px 0 4px; }
  #definition .sec-hd{ margin:14px 0 6px; }
  #definition p{ font-size:13.5px; line-height:1.6; color:var(--ink); margin:0; max-width:760px; }
  .head{ display:flex; align-items:baseline; justify-content:space-between; gap:16px; flex-wrap:wrap; }
  .head h2{ margin:0; font-size:21px; }
  .unit{ color:var(--muted); font-size:13px; }
  .controls{ display:flex; gap:6px; margin:18px 0 10px; flex-wrap:wrap; align-items:center; }
  #cmpbar{ margin:2px 0 14px; }
  .ctl-lab{ font-size:11.5px; color:var(--muted); margin-left:6px; }
  .sel{ border:1px solid var(--line); background:var(--panel); color:var(--ink); border-radius:10px;
        padding:6px 10px; font-size:13px; cursor:pointer; max-width:220px; }
  .corr{ font-size:12.5px; color:var(--accent); font-weight:600; margin-left:4px; }
  .seg{ display:inline-flex; background:var(--panel); border:1px solid var(--line);
        border-radius:10px; overflow:hidden; }
  .seg button{ border:0; background:transparent; color:var(--muted); padding:7px 15px;
        font-size:13px; cursor:pointer; }
  .seg button.on{ background:var(--accent); color:#fff; font-weight:600; }
  .btn{ border:1px solid var(--line); background:var(--panel); color:var(--ink); border-radius:10px;
        padding:7px 13px; font-size:13px; cursor:pointer; transition:background .12s;
        text-decoration:none; display:inline-flex; align-items:center; }
  .btn:hover{ background:var(--accent-soft); }
  .card{ background:var(--panel); border:1px solid var(--line); border-radius:14px;
         padding:14px 8px 6px; position:relative; }
  svg{ display:block; width:100%; height:auto; }
  .legend{ display:flex; gap:18px; padding:4px 14px 12px; font-size:12.5px; color:var(--muted); }
  .legend span{ display:inline-flex; align-items:center; gap:7px; }
  .dot{ width:11px; height:3px; border-radius:2px; display:inline-block; }
  .stats{ display:flex; gap:26px; margin-top:16px; flex-wrap:wrap; }
  .stat{ font-size:12.5px; color:var(--muted); }
  .stat b{ display:block; font-size:18px; color:var(--ink); font-weight:650; margin-top:2px; }
  #tip{ position:fixed; pointer-events:none; background:var(--ink); color:var(--bg);
        padding:8px 11px; border-radius:9px; font-size:12.5px; line-height:1.5;
        opacity:0; transition:opacity .08s; white-space:nowrap; z-index:9;
        box-shadow:0 6px 20px rgba(0,0,0,.25); }
  #tip .d{ opacity:.7; font-size:11px; }
  .foot{ color:var(--muted); font-size:11.5px; margin-top:20px; }
  .sec-hd{ font-size:13px; font-weight:700; letter-spacing:.02em; margin:28px 0 2px; color:var(--ink); }
  .statstable{ margin-top:12px; }
  .tbl-note{ font-size:11.5px; color:var(--muted); margin-bottom:6px; }
  .tbl-wrap{ max-height:230px; overflow:auto; border:1px solid var(--line); border-radius:10px; }
  .statstable table{ width:100%; border-collapse:collapse; font-size:12.5px; }
  .statstable th, .statstable td{ padding:6px 12px; text-align:right; white-space:nowrap; }
  .statstable th:first-child, .statstable td:first-child{ text-align:left; }
  .statstable thead th{ position:sticky; top:0; background:var(--panel); color:var(--muted);
        font-weight:600; border-bottom:1px solid var(--line); }
  .statstable tbody tr:nth-child(even){ background:var(--accent-soft); }
  #analysis{ margin-top:8px; max-width:760px; }
  #analysis .auto{ background:var(--accent-soft); border-left:3px solid var(--accent);
        border-radius:0 9px 9px 0; padding:11px 14px; font-size:13px; margin-bottom:12px; }
  #analysis .prose p{ font-size:13.5px; line-height:1.62; color:var(--ink); margin:0 0 10px; }

  /* ===== Design layer : editorial, grande typo, dock flottant ===== */
  [hidden]{ display:none !important; }
  body{ -webkit-font-smoothing:antialiased; text-rendering:optimizeLegibility; letter-spacing:-.005em; }
  body.noscroll{ overflow:hidden; }
  ::selection{ background:var(--hl); color:#0B0B0D; }
  button{ font-family:inherit; }
  :focus-visible{ outline:2px solid var(--accent); outline-offset:3px; border-radius:6px; }
  .app{ display:block; }
  main{ max-width:1240px; margin:0 auto; padding:clamp(28px,5vw,64px) clamp(18px,4vw,56px) 170px; }

  /* Dock flottant */
  #dock{ position:fixed; left:50%; bottom:18px; transform:translateX(-50%); z-index:70; display:flex; align-items:center;
         gap:6px; max-width:calc(100vw - 20px); background:var(--ink); color:var(--bg); padding:6px; border-radius:999px;
         box-shadow:0 20px 56px rgba(0,0,0,.30); }
  .dock-items{ display:flex; gap:2px; overflow-x:auto; min-width:0; scrollbar-width:none; }
  .dock-items::-webkit-scrollbar{ display:none; }
  #dock button{ border:0; background:transparent; color:inherit; font-size:13.5px; font-weight:600; padding:10px 16px;
         border-radius:999px; cursor:pointer; white-space:nowrap; opacity:.7; transition:background .2s, opacity .2s, color .2s; }
  #dock button:hover{ opacity:1; background:rgba(128,128,128,.24); }
  #dock button.active{ background:var(--bg); color:var(--ink); opacity:1; }
  #dock .mark{ font-family:var(--display); font-weight:800; font-size:16px; letter-spacing:-.04em; opacity:1; padding:10px 14px; }
  #dock .sep{ width:1px; height:20px; background:currentColor; opacity:.22; flex:0 0 auto; }
  .langtoggle{ display:inline-flex; flex:0 0 auto; }
  #dock .langtoggle button{ padding:8px 11px; font-size:12px; letter-spacing:.02em; }
  #dock .langtoggle button.on{ background:var(--hl); color:#0B0B0D; opacity:1; }

  /* Index plein ecran */
  #index{ position:fixed; inset:0; z-index:60; overflow-y:auto; padding:26px clamp(20px,5vw,72px) 140px;
          background:color-mix(in srgb, var(--bg) 93%, transparent); -webkit-backdrop-filter:blur(22px); backdrop-filter:blur(22px);
          opacity:0; visibility:hidden; transform:translateY(16px);
          transition:opacity .28s ease, transform .4s cubic-bezier(.2,.8,.2,1), visibility 0s linear .4s; }
  #index.open{ opacity:1; visibility:visible; transform:none; transition-delay:0s; }
  .ix-top{ display:flex; align-items:center; gap:14px; margin-bottom:18px; }
  .ix-search{ flex:1; max-width:560px; font:inherit; font-size:16px; color:var(--ink); background:var(--panel);
          border:1px solid var(--line); border-radius:999px; padding:13px 20px; outline:none; }
  .ix-search:focus{ border-color:var(--ink); }
  .ix-close{ margin-left:auto; width:46px; height:46px; border-radius:50%; border:1px solid var(--line); background:var(--panel);
          color:var(--ink); cursor:pointer; display:grid; place-items:center; transition:background .2s,color .2s; }
  .ix-close:hover{ background:var(--ink); color:var(--bg); }
  .ix-sub{ margin:0 0 6px; max-width:60ch; font-size:14px; color:var(--muted); line-height:1.5; }
  .ix-sec h3{ font-family:var(--display); font-weight:760; font-size:clamp(28px,4.6vw,60px); letter-spacing:-.045em; line-height:1; margin:42px 0 16px; }
  .ix-list{ columns:2 360px; column-gap:48px; }
  .ix-item{ position:relative; z-index:0; display:block; break-inside:avoid; width:100%; text-align:left; border:0; background:none;
          color:var(--ink); font-size:clamp(19px,2.3vw,32px); font-weight:560; letter-spacing:-.02em; line-height:1.3;
          padding:6px 8px; margin-left:-8px; cursor:pointer; transition:color .15s; }
  .ix-item::before{ content:""; position:absolute; inset:2px 0; background:var(--hl); border-radius:8px; z-index:-1;
          transform:scaleX(0); transform-origin:left; transition:transform .32s cubic-bezier(.2,.8,.2,1); }
  .ix-item:hover::before, .ix-item.active::before{ transform:scaleX(1); }
  .ix-item:hover, .ix-item.active{ color:#0B0B0D; }
  #index.open .ix-item{ animation:ixIn .55s cubic-bezier(.2,.8,.2,1) both; animation-delay:calc(var(--i) * 16ms + 120ms); }
  @keyframes ixIn{ from{ opacity:0; transform:translateY(14px); } to{ opacity:1; transform:none; } }

  /* En-tete de serie */
  .head{ display:flex; align-items:flex-end; justify-content:space-between; gap:24px; flex-wrap:wrap; margin-bottom:6px; }
  .head h2{ margin:0; font-family:var(--display); font-weight:760; font-size:clamp(36px,6.2vw,92px); line-height:.96; letter-spacing:-.045em; max-width:18ch; }
  .head-r{ display:flex; align-items:center; gap:12px; }
  .unit{ border:1px solid var(--line); background:var(--panel); color:var(--ink); border-radius:999px; padding:7px 15px; font-size:13px; font-weight:600; }
  .stepper{ display:flex; gap:8px; }
  .stepper button{ width:46px; height:46px; border-radius:50%; border:1px solid var(--line); background:var(--panel); color:var(--ink);
          cursor:pointer; display:grid; place-items:center; transition:background .2s, color .2s, border-color .2s; }
  .stepper button:hover{ background:var(--ink); color:var(--bg); border-color:var(--ink); }
  #source{ margin-top:18px; font-size:13.5px; color:var(--muted); }
  #definition{ background:none; border-radius:0; border-top:1px solid var(--line); padding:22px 0 0; margin:34px 0 6px;
          display:grid; grid-template-columns:150px 1fr; gap:10px 32px; }
  #definition .sec-hd{ margin:3px 0 0; font-family:var(--body); font-size:13px; font-weight:600; letter-spacing:0; color:var(--muted); }
  #definition p{ font-size:clamp(16px,1.5vw,19px); line-height:1.6; max-width:68ch; letter-spacing:-.01em; }
  .controls{ margin:30px 0 12px; gap:10px; }
  #cmpbar{ margin:4px 0 16px; }
  .ctl-lab{ font-size:13px; }
  .seg{ border-radius:999px; padding:3px; gap:2px; background:var(--panel); }
  .seg button{ border-radius:999px; padding:8px 16px; font-weight:600; transition:background .2s, color .2s; }
  .seg button.on{ background:var(--ink); color:var(--bg); }
  .btn{ border-radius:999px; padding:9px 16px; font-weight:600; transition:background .2s, color .2s, border-color .2s; }
  .btn:hover{ background:var(--ink); color:var(--bg); border-color:var(--ink); }
  .sel{ border-radius:999px; padding:9px 16px; }
  .card{ border-radius:30px; padding:24px 14px 10px; }
  .legend{ padding:6px 22px 16px; }
  .sec-hd{ font-family:var(--display); font-size:clamp(26px,3.2vw,42px); font-weight:730; letter-spacing:-.04em; margin:76px 0 18px; }
  .stats{ display:grid; grid-template-columns:repeat(4,1fr); gap:0 28px; margin-top:8px; }
  .stat{ border-top:1px solid var(--line); padding:14px 0 24px; font-size:13px; }
  .stat b{ font-family:var(--display); font-size:clamp(28px,3.2vw,44px); font-weight:730; letter-spacing:-.045em; margin:8px 0 4px; font-variant-numeric:tabular-nums; }
  .tbl-wrap{ border-radius:20px; }
  #analysis{ max-width:none; }
  #analysis .prose{ max-width:68ch; }
  #analysis .prose p{ font-size:17px; line-height:1.72; }
  #analysis .auto{ background:var(--ink); color:var(--bg); border-left:0; border-radius:20px; padding:20px 24px; font-size:15.5px; line-height:1.6; max-width:68ch; margin-bottom:26px; }
  .foot{ margin-top:34px; }
  .dl-draw{ stroke-dasharray:1; stroke-dashoffset:0; animation:dl-draw 1s cubic-bezier(.65,0,.35,1) both; }
  @keyframes dl-draw{ from{ stroke-dashoffset:1; } to{ stroke-dashoffset:0; } }
  .dl-fade{ animation:dl-fade 1.3s ease both; }
  @keyframes dl-fade{ from{ opacity:0; } to{ opacity:1; } }
  #tip{ border-radius:14px; padding:10px 14px; }

  /* Pages */
  .page{ max-width:1000px; }
  #mission, #model{ max-width:none; }
  /* Sous-navigation (Outils, Modele de prevision) */
  .subnav:empty{ display:none; }
  .subnav{ max-width:1000px; margin:0 0 34px; }
  .subnav-seg{ display:inline-flex; flex-wrap:wrap; }
  #model .subnav-seg{ margin:0 0 40px; }
  /* Accueil */
  .land-kick{ font-size:14px; font-weight:650; color:rgba(255,255,255,.7); margin:0 0 18px; }
  .land-h{ max-width:12ch; }
  .land-lead{ font-size:clamp(18px,2vw,24px); line-height:1.45; letter-spacing:-.012em; max-width:44ch; margin:0 0 36px; color:rgba(255,255,255,.88); }
  .land-live{ display:grid; grid-template-columns:repeat(4,minmax(0,1fr)); gap:14px; margin:0; }
  .land-stat{ border-top:1px solid rgba(255,255,255,.22); padding-top:12px; display:flex; flex-direction:column; gap:4px; }
  .land-stat span{ font-size:13px; color:rgba(255,255,255,.66); }
  .land-stat b{ font-family:var(--display); font-size:clamp(24px,2.6vw,34px); font-weight:740; letter-spacing:-.03em; font-variant-numeric:tabular-nums; }
  .land-stat small{ font-size:12.5px; color:rgba(255,255,255,.55); }
  .hero .land-cta{ background:#FFFFFF; color:#00294D; margin:0; }
  .land-ctas{ display:flex; flex-wrap:wrap; gap:14px 22px; align-items:center; margin:0 0 40px; }
  .land-cta2{ background:none; border:0; padding:6px 0; font:inherit; font-size:15px; font-weight:650; color:#FFFFFF; text-decoration:underline; text-underline-offset:4px; cursor:pointer; }
  #land-tools{ scroll-margin-top:24px; margin:0 0 18px; }
  .land-h2{ font-family:var(--display); font-size:clamp(28px,3.6vw,46px); font-weight:750; letter-spacing:-.035em; margin:0 0 8px; color:var(--ink); }
  .land-sub{ font-size:16px; color:var(--muted); margin:0 0 24px; }
  .land-tools{ display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:14px; }
  .land-tool{ display:block; background:var(--panel); border:1px solid var(--line); border-radius:20px; padding:20px 22px; color:var(--ink); text-decoration:none; transition:border-color .2s, transform .25s; }
  .land-tool:hover{ border-color:var(--ink); transform:translateY(-2px); }
  .land-tool b{ font-family:var(--display); font-size:19px; font-weight:730; letter-spacing:-.025em; }
  .land-tool b::after{ content:" \2192"; color:var(--accent); }
  .land-tool p{ margin:8px 0 0; font-size:14.5px; line-height:1.55; color:var(--muted); }
  .land-cards{ display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:14px; margin:0 0 48px; }
  .land-facts{ margin:14px 0 0; display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:16px 30px; }
  .land-facts dt{ font-size:13px; font-weight:700; color:var(--ink); margin:0 0 4px; }
  .land-facts dd{ margin:0; font-size:14.5px; line-height:1.6; color:var(--muted); }
  .land-card{ display:flex; flex-direction:column; gap:10px; background:var(--panel); border:1px solid var(--line); border-radius:26px; padding:26px 26px 22px; color:var(--ink); text-decoration:none; transition:border-color .2s, transform .25s; }
  .land-card:hover{ border-color:var(--ink); transform:translateY(-2px); }
  .land-num{ font-size:13px; font-weight:700; color:var(--muted); font-variant-numeric:tabular-nums; }
  .land-card b{ font-family:var(--display); font-size:24px; font-weight:740; letter-spacing:-.03em; line-height:1.1; }
  .land-card p{ margin:0; font-size:15px; line-height:1.55; color:var(--muted); }
  .land-card ul{ margin:4px 0 6px; padding-left:18px; font-size:14.5px; line-height:1.7; }
  .land-go{ margin-top:auto; font-weight:700; font-size:14.5px; color:var(--accent); }
  .land-go::after{ content:" \2192"; }
  @media (max-width:900px){ .land-tools{ grid-template-columns:repeat(2,minmax(0,1fr)); } .land-cards{ grid-template-columns:1fr; } .land-live{ grid-template-columns:repeat(2,minmax(0,1fr)); } }
  @media (max-width:620px){ .land-tools, .land-facts{ grid-template-columns:1fr; } }
  /* Methodologie */
  .mt-list{ display:flex; flex-direction:column; gap:18px; margin:0 0 18px; }
  .mt-card{ background:var(--panel); border:1px solid var(--line); border-radius:26px; padding:26px 30px; }
  .mt-card + .pr-sec{ margin-top:40px; }
  .mt-hd{ display:flex; align-items:center; gap:14px; flex-wrap:wrap; margin:0 0 8px; }
  .mt-hd h3{ font-family:var(--display); font-size:clamp(22px,2.4vw,30px); font-weight:740; letter-spacing:-.03em; margin:0; flex:1 1 auto; }
  .mt-what{ font-size:16px; line-height:1.6; margin:0 0 18px; max-width:72ch; }
  .mt-grid{ display:grid; grid-template-columns:1.25fr 1fr; gap:30px; }
  .mt-lab{ font-size:12.5px; font-weight:700; letter-spacing:.06em; text-transform:uppercase; color:var(--muted); margin:0 0 8px; }
  .mt-grid ul + .mt-lab{ margin-top:18px; }
  .mt-card ul{ margin:0; padding-left:18px; } .mt-card li{ font-size:14.5px; line-height:1.65; margin:0 0 6px; }
  .mt-up{ font-size:14.5px; line-height:1.6; margin:0; }
  .mt-card a{ color:var(--accent); }
  .mt-det summary{ cursor:pointer; font-weight:650; color:var(--accent); }
  .mt-det ul{ margin-top:8px; }
  .mt-docs{ display:flex; flex-direction:column; gap:12px; }
  .mt-docs .m-doc{ margin:0; }
  @media (max-width:820px){ .mt-grid{ grid-template-columns:1fr; gap:18px; } .mt-card{ padding:22px 20px; } }
  .m-rest{ max-width:1000px; }
  .page .m-kicker{ text-transform:none; letter-spacing:0; font-size:14px; font-weight:600; color:var(--muted);
          display:flex; align-items:center; gap:9px; margin:0 0 16px; }
  .page .m-kicker::before{ content:""; width:9px; height:9px; border-radius:50%; background:var(--hl); box-shadow:0 0 0 1.5px var(--ink); }
  .page .m-title{ font-family:var(--display); font-weight:760; font-size:clamp(34px,5.4vw,78px); line-height:.98; letter-spacing:-.045em; max-width:17ch; margin:0 0 24px; }
  .page .m-lead{ font-size:clamp(17px,1.7vw,21px); line-height:1.55; letter-spacing:-.012em; color:var(--ink); max-width:60ch; margin-bottom:44px; }
  .page .m-steps{ gap:30px; margin-bottom:44px; }
  .page .m-step{ background:none; border:0; border-top:2px solid var(--ink); border-radius:0; padding:16px 0 0; }
  .page .m-num{ background:none; padding:0; border-radius:0; color:var(--muted); font-size:14px; font-weight:600; }
  .page .m-step b{ font-family:var(--display); font-size:22px; letter-spacing:-.03em; font-weight:720; }
  .page .m-step p{ font-size:15px; line-height:1.6; }
  .page .m-source{ background:var(--panel); border:1px solid var(--line); border-radius:26px; padding:26px 30px; margin-bottom:22px; }
  .page .m-source-hd{ text-transform:none; letter-spacing:0; font-size:14px; font-weight:600; color:var(--muted); }
  .page .m-source p{ font-size:15.5px; line-height:1.7; }
  .page .m-doc{ border:1px solid var(--line); border-radius:26px; background:var(--panel); }
  .page .m-doc:hover{ box-shadow:none; transform:none; border-color:var(--ink); }
  .page .m-doc-ico{ background:var(--ink); color:var(--bg); border-radius:12px; }
  .page .m-notes{ border-top:1px solid var(--line); padding-top:22px; }
  .page .m-notes-hd{ text-transform:none; letter-spacing:0; font-size:14px; font-weight:600; color:var(--muted); }
  .page .m-notes li{ font-size:15px; line-height:1.7; }
  .page .m-badge{ background:var(--panel); border:1px solid var(--line); }
  .page .m-cta{ display:inline-flex; align-items:center; gap:16px; background:var(--ink); color:var(--bg); border:0; border-radius:999px;
          padding:8px 8px 8px 24px; font-size:15px; font-weight:650; cursor:pointer; text-decoration:none; margin:6px 0 28px; transition:transform .25s; }
  .page .m-cta:hover{ opacity:1; transform:translateY(-2px); }
  .page .m-cta::after{ content:""; width:36px; height:36px; border-radius:50%; flex:0 0 auto;
          background:var(--hl) url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='%230B0B0D' stroke-width='2.2' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpath d='M5 12h14M13 6l6 6-6 6'/%3E%3C/svg%3E") center/17px no-repeat; }
  .th-sec{ margin-top:80px; }
  .th-sec h3{ font-family:var(--display); font-size:clamp(26px,3.4vw,46px); letter-spacing:-.04em; font-weight:740; border-bottom:0; padding-bottom:0; margin-bottom:18px; }
  .th-sec h4{ font-family:var(--display); font-size:19px; letter-spacing:-.025em; font-weight:700; }
  .th-sec p, .th-sec li{ font-size:15.5px; line-height:1.75; }
  .th-chip{ background:var(--panel); border:1px solid var(--line); border-radius:999px; padding:8px 15px; transition:background .2s, color .2s; }
  .th-chip:hover{ background:var(--ink); color:var(--bg); border-color:var(--ink); }
  .th-eq, .th-call, .th-tbl, .th-sym{ border-radius:18px; }

  /* Hero : l'escalier du taux directeur */
  .hero{ margin:0 0 clamp(70px,9vw,130px); }
  .hero-h{ font-family:var(--display); font-weight:780; font-size:clamp(46px,9vw,146px); line-height:.92; letter-spacing:-.055em;
          margin:0 0 clamp(22px,3.4vw,44px); max-width:13ch; }
  .nw{ white-space:nowrap; }
  .hero-fig{ display:flex; align-items:flex-end; gap:16px 30px; flex-wrap:wrap; margin-bottom:10px; }
  .hero-num{ font-family:var(--display); font-weight:780; font-size:clamp(72px,14vw,224px); line-height:.82; letter-spacing:-.065em;
          font-variant-numeric:tabular-nums; min-width:5.4ch; }
  .hero-cap{ display:flex; flex-direction:column; gap:3px; font-size:15px; color:var(--muted); padding-bottom:12px; max-width:32ch; line-height:1.4; }
  .hero-cap b{ color:var(--ink); font-weight:650; font-size:17px; letter-spacing:-.01em; }
  .stairwrap{ position:relative; margin-top:10px; cursor:crosshair; touch-action:pan-y; }
  .stair{ width:100%; height:clamp(200px,30vw,370px); display:block; overflow:visible; }
  .stdots{ position:absolute; inset:0; pointer-events:none; }
  .mk{ position:absolute; width:13px; height:13px; border-radius:50%; background:var(--accent); box-shadow:0 0 0 3px var(--bg);
          transform:translate(-50%,-50%) scale(0); transition:transform .4s cubic-bezier(.3,1.7,.5,1); }
  .mk.up{ background:var(--hike); }
  .mk.on{ transform:translate(-50%,-50%) scale(1); }
  .stcur{ position:absolute; top:0; bottom:0; width:1.5px; margin-left:-.75px; background:var(--ink); opacity:0; pointer-events:none; transition:opacity .15s; }
  .stcur.on{ opacity:.85; }
  .stair-axis{ position:relative; height:26px; margin-top:10px; }
  .stair-axis span{ position:absolute; transform:translateX(-50%); font-size:12.5px; color:var(--muted); font-variant-numeric:tabular-nums; }
  .hero-foot{ display:flex; align-items:center; justify-content:space-between; gap:22px; flex-wrap:wrap; margin-top:26px; }
  .hero-note{ margin:0; font-size:14px; line-height:1.55; color:var(--muted); max-width:58ch; }
  .hero-key{ display:inline-flex; gap:18px; margin-top:10px; font-size:13px; color:var(--muted); }
  .hero-key span{ display:inline-flex; align-items:center; gap:7px; }
  .hero-key i{ width:10px; height:10px; border-radius:50%; background:var(--accent); display:inline-block; }
  .hero-key i.up{ background:var(--hike); }

  @media (max-width:820px){ .stats{ grid-template-columns:repeat(2,1fr); } }
  @media (max-width:720px){ #definition{ grid-template-columns:1fr; } .head h2{ max-width:none; } #dock button{ padding:10px 12px; } }
  @media (prefers-reduced-motion: reduce){ *{ animation:none !important; transition:none !important; } }

  /* ===== Brand layer : BMCE Capital (marine #00294D, bleu #0092EF, Lato) ===== */
  body{ overflow-x:clip; }
  ::selection{ background:var(--hl); color:#00294D; }
  main{ padding-top:var(--pt); }
  .topbar{ position:absolute; top:0; left:0; right:0; z-index:20; pointer-events:none; }
  .topbar-in{ max-width:1240px; margin:0 auto; padding:26px clamp(18px,4vw,56px) 0; display:flex; align-items:center; justify-content:space-between; gap:16px; }
  .logo{ display:block; width:186px; height:33px; background:var(--logo-dark) left center/contain no-repeat; pointer-events:auto; }
  body[data-view="mission"] .logo, body[data-view="model"] .logo{ background-image:var(--logo-white); }
  .top-tag{ font-size:13px; font-weight:700; color:var(--muted); pointer-events:auto; }
  body[data-view="mission"] .top-tag, body[data-view="model"] .top-tag{ color:rgba(255,255,255,.72); }
  @media (prefers-color-scheme: dark){ .logo{ background-image:var(--logo-white); } }
  #dock .langtoggle button.on{ background:var(--blue); color:#fff; }
  #dock{ box-shadow:0 0 0 1px rgba(255,255,255,.18), 0 20px 56px rgba(0,0,0,.30); }
  .ix-item:hover, .ix-item.active{ color:#00294D; }
  .hero{ --ink:#FFFFFF; --muted:rgba(255,255,255,.66); --line:rgba(255,255,255,.14); --bg:var(--navy); --accent:#0092EF; --hike:#FF8A4C;
         background:var(--navy); color:#FFFFFF; margin:calc(var(--pt) * -1) calc(50% - 50vw) clamp(70px,9vw,130px);
         padding:calc(var(--pt) + 14px) 0 clamp(48px,6vw,84px); }
  .hero-in{ max-width:1240px; margin:0 auto; padding:0 clamp(18px,4vw,56px); }
  .hero-disc{ margin:38px 0 0; font-size:12.5px; line-height:1.55; color:var(--muted); max-width:72ch; }
  .page .m-kicker::before{ box-shadow:0 0 0 1.5px var(--ink); }
  .head h2, .page .m-title, .sec-hd{ color:var(--ink); }

  @media (max-width:560px){ #dock .mk-l{ display:none; } }
  /* ===== Pricer obligataire ===== */
  #pricer{ max-width:1180px; }
  /* ===== Desk taux ===== */
  #desk{ max-width:1180px; }
  .dk-tabs{ margin:0 0 26px; }
  .dk-p{ font-size:14px; line-height:1.6; color:var(--muted); margin:0 0 10px; max-width:80ch; }
  .dk-sub{ font-size:11.5px; color:var(--muted); font-weight:400; }
  .dk-num td, .dk-num th{ font-variant-numeric:tabular-nums; white-space:nowrap; }
  .dk-num tr.on td{ background:var(--accent-soft); }
  .dk-up{ color:#15803D; } .dk-dn{ color:#DC2626; }
  .dk-p a, .pr-sec .dk-p a{ color:var(--accent); text-decoration:underline; text-underline-offset:2px; }
  .dk-h2{ font-family:var(--display); font-size:clamp(24px,2.6vw,34px); font-weight:740; letter-spacing:-.03em; margin:46px 0 14px; }
  .dk-hist{ font-size:12.5px; line-height:1.5; color:var(--muted); white-space:nowrap; }
  .dk-sq{ display:inline-block; width:11px; height:11px; border-radius:3px; margin-right:6px; vertical-align:-1px; }
  .dk-carry-in{ display:flex; flex-wrap:wrap; align-items:center; gap:10px 14px; }
  .dk-carry-in input{ width:110px; font:inherit; font-size:15px; color:var(--ink); background:var(--panel); border:1px solid var(--line); border-radius:12px; padding:8px 12px; }
  @media (prefers-color-scheme: dark){ .dk-up{ color:#4ADE80; } .dk-dn{ color:#F87171; } }
  .dk-note .dk-up{ color:#4ADE80; font-weight:650; } .dk-note .dk-dn{ color:#FF7A7A; font-weight:650; }
  .dk-ns{ padding:14px 0; border-top:1px solid rgba(255,255,255,.12); } .dk-ns:first-of-type{ border-top:0; padding-top:0; }
  .dk-nh{ font-size:12px; font-weight:700; letter-spacing:.08em; text-transform:uppercase; color:rgba(255,255,255,.62); margin-bottom:6px; }
  .dk-nl{ font-weight:650; margin:0 0 6px !important; }
  .dk-ns ul{ margin:0; padding-left:18px; } .dk-ns li{ font-size:15.5px; line-height:1.6; margin:2px 0; max-width:92ch; }
  .dk-note{ background:var(--navy); color:#FFFFFF; border-radius:28px; padding:30px 32px; margin:0 0 24px;
            --ink:#FFFFFF; --muted:rgba(255,255,255,.66); --line:rgba(255,255,255,.16); }
  .dk-note p{ font-size:15.5px; line-height:1.65; margin:0 0 14px; max-width:92ch; }
  .dk-note p:last-child{ margin-bottom:0; }
  .dk-note-hd{ display:flex; justify-content:space-between; align-items:flex-start; gap:16px; margin-bottom:18px; }
  .dk-note-t{ font-family:var(--display); font-weight:740; font-size:28px; letter-spacing:-.01em; margin-top:4px; }
  .dk-copy{ background:#FFFFFF; color:var(--navy); border:0; border-radius:999px; padding:9px 18px; font-weight:700; cursor:pointer; white-space:nowrap; }
  .dk-leg{ display:flex; flex-wrap:wrap; gap:8px 20px; font-size:12.5px; color:var(--muted); margin:4px 0 14px; }
  .dk-leg i{ display:inline-block; vertical-align:middle; margin-right:7px; }
  .dk-l1{ width:22px; height:3px; background:var(--blue); border-radius:2px; }
  .dk-l2{ width:22px; height:0; border-top:2px dashed var(--muted); }
  .dk-d1{ width:10px; height:10px; border-radius:50%; background:var(--ink); }
  .dk-d2{ width:9px; height:9px; border-radius:50%; border:1.5px solid var(--muted); }
  .dk-b1{ width:12px; height:12px; border-radius:3px; background:var(--hl); }
  .dk-b2{ width:12px; height:12px; border-radius:3px; background:var(--accent); }
  .dk-tag{ display:inline-block; font-size:11px; font-weight:700; color:#FFFFFF; background:var(--hike); border-radius:999px; padding:1px 8px; margin-left:4px; }
  .dk-kv{ display:grid; grid-template-columns:repeat(auto-fill,minmax(150px,1fr)); gap:10px; margin:6px 0 0; }
  .dk-kv div{ background:var(--panel); border:1px solid var(--line); border-radius:14px; padding:10px 14px; }
  .dk-kv dt{ font-size:12px; color:var(--muted); font-weight:700; } .dk-kv dd{ margin:3px 0 0; font-size:15px; font-variant-numeric:tabular-nums; }
  .dk-pick{ display:flex; align-items:center; gap:12px; margin:0 0 16px; }
  .dk-pick label{ font-size:12.5px; font-weight:700; color:var(--muted); }
  .dk-pick select{ font:inherit; font-size:15px; color:var(--ink); background:var(--panel); border:1px solid var(--line); border-radius:12px; padding:8px 12px; }
  .dk-kpis{ display:grid; grid-template-columns:repeat(auto-fit,minmax(170px,1fr)); gap:14px; margin:0 0 22px; }
  .dk-kpi{ background:var(--panel); border:1px solid var(--line); border-radius:22px; padding:18px 20px; }
  .dk-kpi-v{ font-family:var(--display); font-weight:740; font-size:26px; margin-top:6px; font-variant-numeric:tabular-nums; }
  @media (max-width:640px){ .dk-note{ padding:22px 20px; } .dk-note-hd{ flex-direction:column; } }
  .pr-grid{ display:grid; grid-template-columns:minmax(0,1fr) minmax(0,1.05fr); gap:24px; align-items:start; margin:8px 0 20px; }
  .pr-form{ background:var(--panel); border:1px solid var(--line); border-radius:28px; padding:26px; display:grid; grid-template-columns:1fr 1fr; gap:16px 18px; }
  .pr-f.full{ grid-column:1 / -1; }
  .pr-f label{ display:block; font-size:12.5px; font-weight:700; color:var(--muted); margin-bottom:7px; }
  .pr-f input{ width:100%; font:inherit; font-size:16px; color:var(--ink); background:var(--bg); border:1px solid var(--line); border-radius:14px; padding:11px 14px; font-variant-numeric:tabular-nums; }
  .pr-f input:focus{ outline:none; border-color:var(--accent); box-shadow:0 0 0 3px var(--accent-soft); }
  .pr-f small{ display:block; font-size:12px; color:var(--muted); margin-top:6px; line-height:1.45; }
  .pr-f .seg{ display:flex; flex-wrap:wrap; }
  .pr-out{ background:var(--navy); color:#FFFFFF; border-radius:28px; padding:30px; position:sticky; top:20px;
           --ink:#FFFFFF; --muted:rgba(255,255,255,.66); --line:rgba(255,255,255,.16); transition:opacity .2s; }
  .pr-out.pr-dim{ opacity:.55; }
  .pr-lab{ font-size:13px; font-weight:700; color:var(--muted); }
  .pr-price{ font-family:var(--display); font-weight:740; font-size:clamp(38px,4.8vw,64px); letter-spacing:-.02em; line-height:1.05; margin:8px 0 6px; font-variant-numeric:tabular-nums; }
  .pr-pct{ font-size:16px; color:var(--muted); margin-bottom:20px; }
  .pr-badge{ display:inline-flex; gap:8px; align-items:center; background:rgba(255,255,255,.12); border-radius:999px; padding:8px 15px; font-size:13.5px; margin-bottom:18px; }
  .pr-badge b{ color:#7CC8FF; }
  .pr-kv{ display:grid; grid-template-columns:1fr 1fr; gap:0 22px; margin:0; }
  .pr-kv div{ border-top:1px solid var(--line); padding:11px 0; }
  .pr-kv dt{ font-size:12px; color:var(--muted); }
  .pr-kv dd{ margin:3px 0 0; font-size:17px; font-weight:700; font-variant-numeric:tabular-nums; }
  .pr-small{ display:block; font-size:12px; font-weight:400; color:var(--muted); margin-top:2px; }
  .pr-err{ margin-top:16px; background:#FDECEA; color:#8A1C12; border-radius:14px; padding:12px 16px; font-size:14px; line-height:1.5; }
  .pr-sec{ margin-top:64px; }
  .pr-sec h3{ font-family:var(--display); font-size:clamp(24px,3vw,38px); letter-spacing:-.02em; font-weight:740; margin:0 0 14px; }
  .pr-sec p, .pr-sec li{ font-size:15px; line-height:1.7; max-width:74ch; }
  .pr-sec li{ margin-bottom:8px; }
  .pr-vals{ color:var(--muted); }
  .pr-curve{ background:var(--panel); border:1px solid var(--line); border-radius:24px; padding:16px 14px 6px; margin-bottom:14px; }
  .pr-curve svg{ width:100%; height:auto; display:block; }
  .th-tbl tr.on td{ background:var(--accent-soft); font-weight:700; }
  .th-tbl tr.pr-tot td{ font-weight:800; border-top:2px solid var(--ink); }
  .th-tbl td{ font-variant-numeric:tabular-nums; }
  @media (max-width:900px){ .pr-grid{ grid-template-columns:1fr; } .pr-out{ position:static; } }
  @media (max-width:560px){ .pr-form{ grid-template-columns:1fr; } .pr-kv{ grid-template-columns:1fr; } }

  /* Correctif : approche trop serree sur les grands titres (lettres qui se chevauchaient) */
  .hero-h{ letter-spacing:-.025em; line-height:1.02; }
  .hero-num{ letter-spacing:-.02em; line-height:.95; }
  .head h2, .page .m-title{ letter-spacing:-.022em; line-height:1.04; }
  .ix-sec h3, .sec-hd, .th-sec h3{ letter-spacing:-.018em; }
  .stat b{ letter-spacing:-.02em; }
</style>
</head>
<body>
<div class="app">
  <header class="topbar"><div class="topbar-in">
    <a class="logo" href="#" onclick="selectMission();return false;" role="img" aria-label="BMCE Capital"></a>
    <span class="top-tag" id="top-tag"></span>
  </div></header>
  <nav id="dock" aria-label="Navigation">
    <div class="dock-items" id="dock-items"></div>
    <span class="sep"></span>
    <div class="langtoggle" id="langtoggle">
      <button data-lang="fr">FR</button>
      <button data-lang="en">EN</button>
    </div>
  </nav>
  <div id="index" aria-hidden="true">
    <div class="ix-top">
      <input id="ix-q" class="ix-search" type="search" autocomplete="off">
      <button class="ix-close" id="ix-close" aria-label="Close"><svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><path d="M6 6l12 12M18 6L6 18"/></svg></button>
    </div>
    <p class="ix-sub" id="sidebar-sub"></p>
    <div id="ix-body"></div>
  </div>
  <main>
    <div id="subnav" class="subnav"></div>
    <div class="head" id="head">
      <div>
        <h2 id="title"></h2>
        <div id="source"></div>
      </div>
      <div class="head-r">
        <span class="unit" id="unit"></span>
        <div class="stepper">
          <button id="prev" aria-label="Previous"><svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M19 12H5M11 6l-6 6 6 6"/></svg></button>
          <button id="next" aria-label="Next"><svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12h14M13 6l6 6-6 6"/></svg></button>
        </div>
      </div>
    </div>
    <div id="definition">
      <h3 class="sec-hd" id="def-hd"></h3>
      <p id="def-text"></p>
    </div>
    <section id="mission" class="page"></section>
    <section id="model" class="page"></section>
    <section id="method" class="page"></section>
    <section id="supervisor" class="page"></section>
    <section id="recruiters" class="page"></section>
    <section id="correlation" class="page"></section>
    <section id="theory" class="page"></section>
    <section id="pricer" class="page"></section>
    <section id="desk" class="page"></section>
    <div class="controls" id="controls">
      <div class="seg" id="gran"></div>
      <button class="btn" id="exp-series"></button>
      <a class="btn" id="exp-matrix" href="features.csv" download="bmce-capital-ip-features.csv"></a>
    </div>
    <div class="controls" id="cmpbar">
      <span class="ctl-lab" id="lab-transform"></span>
      <div class="seg" id="tf">
        <button data-t="level" class="on"></button>
        <button data-t="yoy"></button>
        <button data-t="base100"></button>
        <button data-t="zscore"></button>
      </div>
      <span class="ctl-lab" id="lab-compare"></span>
      <select id="cmp" class="sel"></select>
      <div class="seg" id="cmpmode" style="display:none">
        <button data-m="overlay" class="on"></button>
        <button data-m="spread"></button>
      </div>
      <span id="corr" class="corr"></span>
    </div>
    <div class="card" id="card">
      <svg id="chart" viewBox="0 0 960 440" preserveAspectRatio="none"></svg>
      <div class="legend" id="legend"></div>
    </div>
    <h3 class="sec-hd" id="stats-hd"></h3>
    <div class="stats" id="stats"></div>
    <div class="statstable" id="statstable"></div>
    <h3 class="sec-hd" id="ana-hd"></h3>
    <div id="analysis"></div>
    <p class="foot" id="foot"></p>
  </main>
</div>
<div id="tip"></div>

<script>
const DATA_FR = __DATA__;
const DATA_EN = __DATA_EN__;
const TAXO_FR = __TAXO__;
const TAXO_EN = __TAXO_EN__;
const CORR_FR = __CORR__;
const CORR_EN = __CORR_EN__;
const THEORY_FR = __THEORY_FR__;
const THEORY_EN = __THEORY_EN__;
const CURVE = __CURVE__;
const DESK = __DESK__;
const TRESOR = __TRESOR__;
/*__PRICER__*/
/*__DESK_JS__*/
function C(){ return LANG==="en" ? CORR_EN : CORR_FR; }
let LANG = (function(){ try{ return localStorage.getItem("dl_lang")==="en" ? "en" : "fr"; }catch(e){ return "fr"; } })();
function D(){ return LANG==="en" ? DATA_EN : DATA_FR; }
function T(){ return LANG==="en" ? TAXO_EN : TAXO_FR; }
const NS = "http://www.w3.org/2000/svg";
const M = {l:58, r:22, t:22, b:34}, W=960, H=440;
let ANIM = false;
const state = { id:null, view:"mission", gran:"M", source:"", transform:"level", compareId:null, compareMode:"overlay" };
const CMP_COLOR = "#8b5cf6";

/* ---------- i18n (UI chrome) ---------- */
const UI = {
  sidebarSub: {fr:"Les inputs de la décision de Bank Al-Maghrib · définitions, statistiques et analyse des mouvements",
               en:"The inputs behind Bank Al-Maghrib's rate decision · definitions, statistics and analysis of the moves"},
  navHome: {fr:"Accueil", en:"Home"},
  navTools: {fr:"Outils", en:"Tools"},
  navModel: {fr:"Modèle de prévision", en:"Forecast model"},
  navMethod: {fr:"Méthodologie", en:"Methodology"},
  navSupervisor: {fr:"Stage", en:"Internship"},
  navRecruiters: {fr:"Recrutement", en:"Recruiting"},
  navCorrelation: {fr:"Analyse de corrélation", en:"Correlation analysis"},
  navTheory: {fr:"Théorie du modèle", en:"Model theory"},
  navIndex: {fr:"Indicateurs", en:"Indicators"},
  navPricer: {fr:"Pricer obligataire", en:"Bond pricer"},
  navDesk: {fr:"Desk taux", en:"Rates desk"},
  topTag: {fr:"Projet de stage, desk taux", en:"Internship project, rates desk"},
  searchPh: {fr:"Chercher un indicateur", en:"Search an indicator"},
  closeTitle: {fr:"Fermer", en:"Close"},
  prevTitle: {fr:"Indicateur précédent", en:"Previous indicator"},
  nextTitle: {fr:"Indicateur suivant", en:"Next indicator"},
  definition: {fr:"Définition", en:"Definition"},
  csvSeries: {fr:"CSV série", en:"Series CSV"},
  csvSeriesTitle: {fr:"Télécharger cette série en CSV", en:"Download this series as CSV"},
  matrix: {fr:"Matrice (features)", en:"Feature matrix"},
  matrixTitle: {fr:"Télécharger la matrice de features alignée au mensuel", en:"Download the monthly-aligned feature matrix"},
  transform: {fr:"Transformer", en:"Transform"},
  tfLevel: {fr:"Niveau", en:"Level"},
  tfYoy: {fr:"Δ 1 an", en:"Δ 1y"},
  tfBase100: {fr:"Base 100", en:"Base 100"},
  tfZscore: {fr:"Z-score", en:"Z-score"},
  compare: {fr:"Comparer", en:"Compare"},
  comparePh: {fr:"Comparer à…", en:"Compare to…"},
  overlay: {fr:"Superposer", en:"Overlay"},
  spread: {fr:"Écart", en:"Spread"},
  corr: {fr:"corrélation r = ", en:"correlation r = "},
  statsHd: {fr:"Statistiques descriptives", en:"Descriptive statistics"},
  anaHd: {fr:"Analyse", en:"Analysis"},
  statLast: {fr:"Dernier point", en:"Latest point"},
  statMean: {fr:"Moyenne", en:"Mean"},
  statOverPeriod: {fr:"sur la période", en:"over the period"},
  statMedian: {fr:"Médiane", en:"Median"},
  statStd: {fr:"Écart-type", en:"Std dev"},
  statLevel: {fr:"niveau", en:"level"},
  statMin: {fr:"Min", en:"Min"},
  statMax: {fr:"Max", en:"Max"},
  statVol: {fr:"Volatilité", en:"Volatility"},
  statChanges: {fr:"variations", en:"changes"},
  statObs: {fr:"Observations", en:"Observations"},
  statPoints: {fr:"points", en:"points"},
  thYear: {fr:"Année", en:"Year"},
  thN: {fr:"n", en:"n"},
  computedOn: {fr:"Calculées sur : ", en:"Computed on: "},
  source: {fr:"Source : ", en:"Source: "},
  footHover: {fr:"Survole un point pour lire la date et la valeur exacte.", en:"Hover a point to read the exact date and value."},
  above: {fr:"au-dessus", en:"above"},
  below: {fr:"en dessous", en:"below"},
  freqM: {fr:"mensuels", en:"monthly"},
  freqQ: {fr:"trimestriels", en:"quarterly"},
  freqA: {fr:"annuels", en:"annual"},
  freqPts: {fr:"points", en:"points"},
  currentReading: {fr:"Lecture actuelle : dernier point à ", en:"Current reading: latest point at "},
  ofItsMean: {fr:"de sa moyenne de ", en:"its mean of "},
  amplitude: {fr:"amplitude ", en:"range "},
  toStr: {fr:" à ", en:" to "},
  onStr: {fr:" sur ", en:" over "},
  spreadLabel: {fr:"Écart", en:"Spread"},
  minusStr: {fr:" moins ", en:" minus "},
  granM: {fr:"Mensuel", en:"Monthly"},
  granQ: {fr:"Trimestriel", en:"Quarterly"},
  granY: {fr:"Annuel", en:"Annual"},
};
function t(key){ return (UI[key] && UI[key][LANG]) || key; }

/* ---------- agregation ---------- */
const MONTHS_FR = ["janv.","févr.","mars","avr.","mai","juin","juil.","août","sept.","oct.","nov.","déc."];
const MONTHS_EN = ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"];
function MONTHS(){ return LANG==="en" ? MONTHS_EN : MONTHS_FR; }
function locale(){ return LANG==="en" ? "en-US" : "fr-FR"; }
function tOf(key){ // "YYYY-MM" -> ms
  const [y,m]=key.split("-").map(Number); return Date.UTC(y,m-1,1);
}
function aggregate(points, gran, agg){
  const keys = Object.keys(points).sort();
  if(gran==="M"){
    return keys.map(k=>{const [y,m]=k.split("-").map(Number);
      return {t:tOf(k), v:points[k], label:MONTHS()[m-1]+" "+y};});
  }
  const buckets = {};
  for(const k of keys){                       // keys triees ascendantes
    const [y,m]=k.split("-").map(Number);
    let bk, lab, t;
    if(gran==="Y"){ bk=""+y; lab=""+y; t=Date.UTC(y,6,1); }
    else { const q=Math.floor((m-1)/3)+1; bk=y+"-Q"+q; lab=(LANG==="en"?"Q":"T")+q+" "+y; t=Date.UTC(y,(q-1)*3+1,1); }
    (buckets[bk]=buckets[bk]||{sum:0,n:0,last:null,lab,t});
    buckets[bk].sum+=points[k]; buckets[bk].n++; buckets[bk].last=points[k]; // last = dernier mois du bucket
  }
  return Object.values(buckets).sort((a,b)=>a.t-b.t)
      .map(b=>({t:b.t, v: agg==="eop" ? b.last : b.sum/b.n, label:b.lab}));
}

/* ---------- helpers ---------- */
function niceTicks(min,max,n){
  const span=max-min||1, step0=span/n, mag=Math.pow(10,Math.floor(Math.log10(step0)));
  const norm=step0/mag, step=(norm>=5?10:norm>=2?5:norm>=1?2:1)*mag/ (norm>=5?2:1);
  const s=(norm>=5?5:norm>=2?2:norm>=1?1:0.5)*mag;
  const lo=Math.floor(min/s)*s, hi=Math.ceil(max/s)*s, out=[];
  for(let v=lo; v<=hi+1e-9; v+=s) out.push(+v.toFixed(6));
  return out;
}
function fmt(v){ const d=D()[state.id].decimals; return v.toLocaleString(locale(),{minimumFractionDigits:d,maximumFractionDigits:d}); }
function fmtWith(v,d){ return v.toLocaleString(locale(),{minimumFractionDigits:d,maximumFractionDigits:d}); }

/* ---------- rendu ---------- */
let RENDER = null;
/* ---------- transformations & comparaison ---------- */
function applyTransform(pts, mode){
  if(!pts.length || mode==="level") return pts;
  if(mode==="yoy"){
    const k=({M:12,Q:4,Y:1})[state.gran]||12; const out=[];
    for(let i=k;i<pts.length;i++) out.push({t:pts[i].t, v:pts[i].v-pts[i-k].v, label:pts[i].label});
    return out;
  }
  if(mode==="base100"){
    const b=pts[0].v; if(!b) return pts; return pts.map(p=>({t:p.t, v:p.v/b*100, label:p.label}));
  }
  if(mode==="zscore"){
    const vs=pts.map(p=>p.v), m=vs.reduce((a,b)=>a+b,0)/vs.length;
    const sd=Math.sqrt(vs.reduce((a,b)=>a+(b-m)*(b-m),0)/vs.length)||1;
    return pts.map(p=>({t:p.t, v:(p.v-m)/sd, label:p.label}));
  }
  return pts;
}
function cmpMainPts(cm){
  const L=cm.lines.reduce((a,b)=>Object.keys(b.points).length>Object.keys(a.points).length?b:a);
  return applyTransform(aggregate(L.points, state.gran, cm.agg), state.transform);
}
function alignPairs(a,b){ const mb=new Map(b.map(p=>[p.t,p.v])); const o=[];
  for(const p of a) if(mb.has(p.t)) o.push([p.v, mb.get(p.t)]); return o; }
function spreadPts(a,b){ const mb=new Map(b.map(p=>[p.t,p.v])); const o=[];
  for(const p of a) if(mb.has(p.t)) o.push({t:p.t, v:p.v-mb.get(p.t), label:p.label}); return o; }
function pearson(pairs){ const n=pairs.length; if(n<3) return null;
  let sx=0,sy=0,sxx=0,syy=0,sxy=0;
  for(const [x,y] of pairs){ sx+=x; sy+=y; sxx+=x*x; syy+=y*y; sxy+=x*y; }
  const cov=sxy-sx*sy/n, vx=sxx-sx*sx/n, vy=syy-sy*sy/n, d=Math.sqrt(vx*vy);
  return d ? cov/d : null; }
function renderCorr(r){
  const el=document.getElementById("corr");
  el.textContent = (r==null) ? "" : t("corr") + r.toLocaleString(locale(),{minimumFractionDigits:2,maximumFractionDigits:2});
}

function draw(){
  const meta=D()[state.id];
  let series=meta.lines.map(L=>({label:L.label,color:L.color,unit:meta.unit,decimals:meta.decimals,pts:applyTransform(aggregate(L.points,state.gran,meta.agg),state.transform)}));
  // Comparaison a une 2e serie
  let corr=null;
  const cmpId=(state.compareId && state.compareId!==state.id && D()[state.compareId]) ? state.compareId : null;
  if(cmpId){
    const cm=D()[cmpId], cmPts=cmpMainPts(cm);
    const prMain=series.reduce((a,b)=>b.pts.length>a.pts.length?b:a);
    corr=pearson(alignPairs(prMain.pts, cmPts));
    if(state.compareMode==="spread"){
      // Ecart calcule en unites mixtes si meta.unit != cm.unit ; on l'affiche neutre pour ne pas induire en erreur.
      const spreadUnit = meta.unit===cm.unit ? meta.unit : "";
      series=[{label:t("spreadLabel")+" (" + meta.name + t("minusStr") + cm.name + ")", color:CMP_COLOR, unit:spreadUnit, decimals:meta.decimals, pts:spreadPts(prMain.pts, cmPts)}];
    } else {
      series=series.concat([{label:cm.name, color:CMP_COLOR, unit:cm.unit, decimals:cm.decimals, pts:cmPts, dashed:true}]);
    }
  }
  renderCorr(corr);
  const allV=series.flatMap(s=>s.pts.map(p=>p.v));
  const allT=series.flatMap(s=>s.pts.map(p=>p.t));
  let ymin=Math.min(...allV), ymax=Math.max(...allV);
  const pad=(ymax-ymin)*0.08||1; ymin-=pad; ymax+=pad;
  if(ymin>0 && ymin<pad*2) ymin=Math.min(0,ymin);
  const tmin=Math.min(...allT), tmax=Math.max(...allT);
  const yticks=niceTicks(ymin,ymax,5);
  ymin=Math.min(ymin,yticks[0]); ymax=Math.max(ymax,yticks[yticks.length-1]);
  const X=t=> M.l+(t-tmin)/(tmax-tmin)*(W-M.l-M.r);
  const Y=v=> H-M.b-(v-ymin)/(ymax-ymin)*(H-M.t-M.b);

  const svg=document.getElementById("chart"); svg.innerHTML="";
  const add=(tag,attrs)=>{const e=document.createElementNS(NS,tag);for(const k in attrs)e.setAttribute(k,attrs[k]);svg.appendChild(e);return e;};

  // gridlines + y labels
  for(const v of yticks){
    add("line",{x1:M.l,x2:W-M.r,y1:Y(v),y2:Y(v),stroke:"var(--line)","stroke-width":1});
    const tx=add("text",{x:M.l-9,y:Y(v)+4,"text-anchor":"end","font-size":11,fill:"var(--muted)"});
    tx.textContent=fmt(v);
  }
  // x labels (annees)
  const y0=new Date(tmin).getUTCFullYear(), y1=new Date(tmax).getUTCFullYear();
  const stepY=(y1-y0)>16?4:2;
  for(let y=Math.ceil(y0/stepY)*stepY; y<=y1; y+=stepY){
    const t=Date.UTC(y,0,1); if(t<tmin||t>tmax) continue;
    add("line",{x1:X(t),x2:X(t),y1:M.t,y2:H-M.b,stroke:"var(--line)","stroke-width":1,"stroke-dasharray":"2 4"});
    const tx=add("text",{x:X(t),y:H-M.b+18,"text-anchor":"middle","font-size":11,fill:"var(--muted)"});
    tx.textContent=y;
  }
  // zero line
  if(ymin<0&&ymax>0) add("line",{x1:M.l,x2:W-M.r,y1:Y(0),y2:Y(0),stroke:"var(--muted)","stroke-width":1});

  // lines
  const animate=ANIM; ANIM=false;
  if(series.length===1 && series[0].pts.length>1){
    const s0=series[0], pl=s0.pts, base=H-M.b;
    const defs=add("defs",{}); const g=document.createElementNS(NS,"linearGradient");
    g.setAttribute("id","areaG"); g.setAttribute("x1","0"); g.setAttribute("x2","0"); g.setAttribute("y1","0"); g.setAttribute("y2","1");
    [["0","0.22"],["1","0"]].forEach(([o,op])=>{ const st=document.createElementNS(NS,"stop"); st.setAttribute("offset",o); st.setAttribute("stop-color",s0.color); st.setAttribute("stop-opacity",op); g.appendChild(st); });
    defs.appendChild(g);
    const da=pl.map((p,i)=>(i?"L":"M")+X(p.t).toFixed(1)+" "+Y(p.v).toFixed(1)).join(" ")+" L"+X(pl[pl.length-1].t).toFixed(1)+" "+base+" L"+X(pl[0].t).toFixed(1)+" "+base+" Z";
    add("path",{d:da,fill:"url(#areaG)",stroke:"none","class":animate?"dl-fade":""});
  }
  for(const s of series){
    const d=s.pts.map((p,i)=>(i?"L":"M")+X(p.t).toFixed(1)+" "+Y(p.v).toFixed(1)).join(" ");
    const at={d,fill:"none",stroke:s.color,"stroke-width":2.4,"stroke-linejoin":"round","stroke-linecap":"round"};
    if(s.dashed) at["stroke-dasharray"]="5 4";
    else if(animate){ at.pathLength="1"; at["class"]="dl-draw"; }
    add("path",at);
  }
  // hover layer
  const hov=add("g",{id:"hov"});
  const overlay=add("rect",{x:M.l,y:M.t,width:W-M.l-M.r,height:H-M.t-M.b,fill:"transparent"});

  RENDER={series,X,Y,tmin,tmax,svg,hov,meta};
  buildLegend(series);
}

function buildLegend(series){
  document.getElementById("legend").innerHTML = series.length>1
    ? series.map(s=>`<span><i class="dot" style="background:${s.color}"></i>${s.label}</span>`).join("")
    : "";
}
function labelOf(key){
  const [y,m]=key.split("-").map(Number);
  const f=D()[state.id].freq;
  if(f==="A") return ""+y;
  if(f==="Q") return ({2:LANG==="en"?"Q1":"T1",5:LANG==="en"?"Q2":"T2",8:LANG==="en"?"Q3":"T3",11:LANG==="en"?"Q4":"T4"}[m]||"")+" "+y;
  return MONTHS()[m-1]+" "+y;
}
function fmtd(v,extra){ const d=D()[state.id].decimals+(extra||0);
  let x=Number(v); if(Math.round(x*Math.pow(10,d))===0) x=0;   // évite l'affichage "-0,0"
  return x.toLocaleString(locale(),{minimumFractionDigits:d,maximumFractionDigits:d}); }
// Panneau de stats descriptives (calculees au build, frequence native ; independantes du toggle).
function renderStats(){
  const st=D()[state.id].stats;
  const statsEl=document.getElementById("stats"), tblEl=document.getElementById("statstable");
  if(!st){ statsEl.innerHTML=""; tblEl.innerHTML=""; return; }
  const tile=(lab,val,sub)=>`<div class="stat">${lab}<b>${val}</b>${sub||""}</div>`;
  statsEl.innerHTML =
    tile(t("statLast"), fmtd(st.last.value), labelOf(st.last.key))+
    tile(t("statMean"), fmtd(st.mean), t("statOverPeriod"))+
    tile(t("statMedian"), fmtd(st.median), "")+
    tile(t("statStd"), fmtd(st.std,1), t("statLevel"))+
    tile(t("statMin"), fmtd(st.min), "")+
    tile(t("statMax"), fmtd(st.max), "")+
    tile(t("statVol"), fmtd(st.vol,1), t("statChanges"))+
    tile(t("statObs"), st.n, t("statPoints"));
  const rows=st.by_period.map(p=>
    `<tr><td>${p.period}</td><td>${p.n}</td><td>${fmtd(p.mean)}</td><td>${fmtd(p.min)}</td><td>${fmtd(p.max)}</td><td>${fmtd(p.vol,1)}</td></tr>`).join("");
  const table=`<div class="tbl-wrap"><table><thead><tr><th>${t("thYear")}</th><th>${t("thN")}</th><th>${t("statMean")}</th><th>${t("statMin")}</th><th>${t("statMax")}</th><th>${t("statVol")}</th></tr></thead><tbody>${rows}</tbody></table></div>`;
  tblEl.innerHTML=(st.main_label?`<div class="tbl-note">${t("computedOn")}<b>${st.main_label}</b></div>`:"")+table;
}
function esc(s){ return s.replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;"); }
function mdBold(s){ return esc(s).replace(/\*\*(.+?)\*\*/g,"<b>$1</b>"); }
// Section Analyse : phrase "lecture actuelle" auto (depuis les stats) + narratif redige a la main.
function renderAnalysis(){
  const m=D()[state.id], st=m.stats, el=document.getElementById("analysis");
  if(!st){ el.innerHTML=""; return; }
  const pos = st.last.value>=st.mean ? t("above") : t("below");
  const freqLab = ({M:t("freqM"),Q:t("freqQ"),A:t("freqA")})[m.freq]||t("freqPts");
  const auto = `${t("currentReading")}<b>${fmtd(st.last.value)}</b> (${labelOf(st.last.key)}), `
    + `${pos} ${t("ofItsMean")}${fmtd(st.mean)} ; ${t("amplitude")}${fmtd(st.min)}${t("toStr")}${fmtd(st.max)}${t("onStr")}${st.n} ${t("statPoints").toLowerCase()} ${freqLab}.`;
  const prose = m.narrative
    ? `<div class="prose">`+m.narrative.split(/\n\s*\n/).map(p=>`<p>${mdBold(p)}</p>`).join("")+`</div>`
    : "";
  el.innerHTML = `<div class="auto">${auto}</div>${prose}`;
}

/* ---------- interaction ---------- */
const tip=document.getElementById("tip");
function nearestByTime(pts,t){
  let lo=0; for(let i=1;i<pts.length;i++){ if(Math.abs(pts[i].t-t)<Math.abs(pts[lo].t-t)) lo=i; } return pts[lo];
}
function onMove(e){
  if(!RENDER) return;
  const {series,X,Y,tmin,tmax,svg,hov,meta}=RENDER;
  const rect=svg.getBoundingClientRect();
  const px=(e.clientX-rect.left)*(W/rect.width);
  if(px<M.l||px>W-M.r){ onLeave(); return; }
  const tCur=tmin+(px-M.l)/(W-M.l-M.r)*(tmax-tmin);
  // grille de reference = serie la plus longue (les series peuvent differer en longueur)
  const grid=series.reduce((a,b)=>b.pts.length>a.pts.length?b:a).pts;
  const ref=nearestByTime(grid,tCur); const t=ref.t, label=ref.label;
  hov.innerHTML="";
  const mk=(tag,a)=>{const el=document.createElementNS(NS,tag);for(const k in a)el.setAttribute(k,a[k]);hov.appendChild(el);};
  mk("line",{x1:X(t),x2:X(t),y1:M.t,y2:H-M.b,stroke:"var(--accent)","stroke-width":1});
  let rows="";
  for(const s of series){
    const p=nearestByTime(s.pts,t); if(!p) continue;
    mk("circle",{cx:X(p.t),cy:Y(p.v),r:4.5,fill:s.color,stroke:"#fff","stroke-width":1.5});
    const sd = (s.decimals!=null) ? s.decimals : meta.decimals;
    const su = (s.unit!=null) ? s.unit : meta.unit;
    rows+=`<div><i class="dot" style="background:${s.color};display:inline-block;margin-right:6px"></i>${s.label} : <b>${fmtWith(p.v,sd)}</b> ${su.split(" ")[0]}</div>`;
  }
  tip.innerHTML=`<div class="d">${label}</div>${rows}`;
  tip.style.opacity=1;
  let tx=e.clientX+14, ty=e.clientY-10;
  if(tx+180>window.innerWidth) tx=e.clientX-180;
  tip.style.left=tx+"px"; tip.style.top=ty+"px";
}
function onLeave(){ tip.style.opacity=0; if(RENDER) RENDER.hov.innerHTML=""; }

/* ---------- nav ---------- */
/* ---------- export CSV ---------- */
function csvEsc(s){ s=String(s); return /[",\n;]/.test(s) ? '"'+s.replace(/"/g,'""')+'"' : s; }
function download(name, text){
  const blob=new Blob(["﻿"+text], {type:"text/csv;charset=utf-8"});
  const url=URL.createObjectURL(blob);
  const a=document.createElement("a"); a.href=url; a.download=name; document.body.appendChild(a); a.click();
  a.remove(); setTimeout(()=>URL.revokeObjectURL(url), 1000);
}
function exportSeries(){
  const m=D()[state.id];
  const keys=[...new Set(m.lines.flatMap(L=>Object.keys(L.points)))].sort();
  const head=["Date", ...m.lines.map(L=>L.label)];
  const rows=[head.map(csvEsc).join(",")];
  for(const k of keys) rows.push([k, ...m.lines.map(L=>L.points[k]??"")].map(csvEsc).join(","));
  download((state.id||"series")+".csv", rows.join("\n"));
}
const IX_ORDER = [];
function buildNav(){
  const dock=document.getElementById("dock-items"); dock.innerHTML="";
  const add=(id,cls,label,fn,title)=>{ const b=document.createElement("button"); b.id=id; if(cls) b.className=cls;
    b.textContent=label; if(title) b.title=title; b.onclick=fn; dock.appendChild(b); };
  add("nav-home","mark","BMCE Capital Markets IP",()=>selectMission(),t("navHome"));
  document.getElementById("nav-home").innerHTML='<span class="mk-l">BMCE Capital Markets </span>IP';
  add("nav-tools","",t("navTools"),()=>selectDesk("note"));
  add("nav-model","",t("navModel"),()=>selectModel());
  add("nav-method","",t("navMethod"),()=>selectMethod());
  add("nav-supervisor","",t("navSupervisor"),()=>selectSupervisor());
  add("nav-recruiters","",t("navRecruiters"),()=>selectRecruiters());
  const body=document.getElementById("ix-body"); body.innerHTML=""; IX_ORDER.length=0; let n=0;
  for(const sec of T()){
    const seen=new Set(), items=[];
    for(const topic of sec.topics){
      if(!(topic.ids && topic.ids.length)) continue;
      for(const id of topic.ids){ if(seen.has(id)) continue; seen.add(id); items.push([id,topic.source]); }
    }
    if(!items.length) continue;
    const wrap=document.createElement("section"); wrap.className="ix-sec";
    const h=document.createElement("h3"); h.textContent=sec.section; wrap.appendChild(h);
    const list=document.createElement("div"); list.className="ix-list";
    for(const [id,src] of items){
      const el=document.createElement("button"); el.className="ix-item"; el.dataset.id=id;
      el.style.setProperty("--i", n++); el.textContent=D()[id].name;
      el.onclick=()=>selectSeries(id,src);
      list.appendChild(el); IX_ORDER.push([id,src]);
    }
    wrap.appendChild(list); body.appendChild(wrap);
  }
  filterIndex();
}
function filterIndex(){
  const q=(document.getElementById("ix-q").value||"").trim().toLowerCase();
  document.querySelectorAll("#ix-body .ix-item").forEach(el=>{ el.hidden = !!q && !el.textContent.toLowerCase().includes(q); });
  document.querySelectorAll("#ix-body .ix-sec").forEach(sec=>{ sec.hidden = ![...sec.querySelectorAll(".ix-item")].some(el=>!el.hidden); });
}
function openIndex(){
  const ix=document.getElementById("index"); ix.classList.add("open"); ix.setAttribute("aria-hidden","false");
  document.body.classList.add("noscroll");
  setTimeout(()=>document.getElementById("ix-q").focus({preventScroll:true}),60);
}
function closeIndex(){
  const ix=document.getElementById("index"); if(!ix.classList.contains("open")) return;
  ix.classList.remove("open"); ix.setAttribute("aria-hidden","true"); document.body.classList.remove("noscroll");
  const q=document.getElementById("ix-q"); q.value=""; filterIndex();
}
function stepSeries(d){
  if(!IX_ORDER.length) return;
  let i=IX_ORDER.findIndex(x=>x[0]===state.id); if(i<0) i=0;
  const [id,src]=IX_ORDER[(i+d+IX_ORDER.length)%IX_ORDER.length];
  selectSeries(id,src);
}
function syncNav(){
  document.querySelectorAll("#ix-body .ix-item").forEach(b=>b.classList.toggle("active", b.dataset.id===state.id && state.view==="series"));
  document.querySelectorAll("#dock-items button").forEach(b=>b.classList.toggle("active", b.id===NAV_GROUP[state.view]));
  renderSubnav();
}
function showView(view){   // "mission" | "supervisor" | "recruiters" | "correlation" | "theory" | "series"
  closeIndex();
  document.body.dataset.view=view;
  for(const p of ["mission","model","method","supervisor","recruiters","correlation","theory","pricer","desk"])
    document.getElementById(p).style.display = view===p?"block":"none";
  for(const el of ["head","definition","controls","cmpbar","card","stats-hd","stats","statstable","ana-hd","analysis","foot"])
    document.getElementById(el).style.display = view==="series"?"":"none";
  window.scrollTo(0,0);
}
function clearHead(){
  document.getElementById("title").textContent="";
  document.getElementById("unit").textContent="";
  document.getElementById("source").textContent="";
}
function selectSeries(id, source){ state.id=id; state.source=source; state.view="series"; ANIM=true; syncNav(); refresh(); }
function selectMission(){ state.view="mission"; syncNav(); clearHead(); renderMission(); showView("mission"); }
function selectModel(){ state.view="model"; syncNav(); clearHead(); renderModel(); showView("model"); }
function selectMethod(){ state.view="method"; syncNav(); clearHead(); renderMethod(); showView("method"); }
function selectSupervisor(){ state.view="supervisor"; syncNav(); clearHead(); renderSupervisor(); showView("supervisor"); }
function selectRecruiters(){ state.view="recruiters"; syncNav(); clearHead(); renderRecruiters(); showView("recruiters"); }
function selectCorrelation(){ state.view="correlation"; syncNav(); clearHead(); renderCorrelation(); showView("correlation"); }
function selectPricer(){ state.view="pricer"; syncNav(); clearHead(); renderPricer(); showView("pricer"); }
function selectDesk(tab){ if(tab) DKS.tab=tab; state.view="desk"; syncNav(); clearHead(); renderDesk(); showView("desk"); }
function selectTheory(){ state.view="theory"; syncNav(); clearHead(); renderTheory(); showView("theory"); const m=document.querySelector("main"); if(m) m.scrollTop=0; }
// Granularites autorisees selon la frequence NATIVE de la serie
const FREQ_GRANS = { M:["M","Q","Y"], Q:["Q","Y"], A:["Y"] };
function buildGran(){
  const allowed = FREQ_GRANS[D()[state.id].freq] || ["M","Q","Y"];
  if(!allowed.includes(state.gran)) state.gran = allowed[0];   // retombe sur la vue la plus fine dispo
  const GRAN_LABEL = {M:t("granM"), Q:t("granQ"), Y:t("granY")};
  document.getElementById("gran").innerHTML =
    allowed.map(g=>`<button data-g="${g}" class="${g===state.gran?'on':''}">${GRAN_LABEL[g]}</button>`).join("");
  // un seul choix (serie annuelle) : on masque le toggle, inutile
  document.getElementById("gran").style.display = allowed.length>1 ? "" : "none";
}
function applyChromeText(){
  document.getElementById("sidebar-sub").textContent = t("sidebarSub");
  document.getElementById("top-tag").textContent=t("topTag");
  const ixq=document.getElementById("ix-q"); if(ixq) ixq.placeholder=t("searchPh");
  document.getElementById("ix-close").title=t("closeTitle");
  document.getElementById("prev").title=t("prevTitle"); document.getElementById("next").title=t("nextTitle");
  document.getElementById("def-hd").textContent = t("definition");
  document.getElementById("exp-series").textContent = t("csvSeries");
  document.getElementById("exp-series").title = t("csvSeriesTitle");
  document.getElementById("exp-matrix").textContent = t("matrix");
  document.getElementById("exp-matrix").title = t("matrixTitle");
  document.getElementById("lab-transform").textContent = t("transform");
  document.getElementById("lab-compare").textContent = t("compare");
  document.querySelector('#tf button[data-t="level"]').textContent = t("tfLevel");
  document.querySelector('#tf button[data-t="yoy"]').textContent = t("tfYoy");
  document.querySelector('#tf button[data-t="base100"]').textContent = t("tfBase100");
  document.querySelector('#tf button[data-t="zscore"]').textContent = t("tfZscore");
  document.querySelector('#cmpmode button[data-m="overlay"]').textContent = t("overlay");
  document.querySelector('#cmpmode button[data-m="spread"]').textContent = t("spread");
  document.getElementById("stats-hd").textContent = t("statsHd");
  document.getElementById("ana-hd").textContent = t("anaHd");
  populateCompareMenu();
  document.querySelectorAll(".langtoggle button").forEach(b=>b.classList.toggle("on", b.dataset.lang===LANG));
  document.getElementById("htmlroot").lang = LANG;
}
function populateCompareMenu(){
  let html=`<option value="">${t("comparePh")}</option>`;
  for(const id in D()) html+=`<option value="${id}" ${id===state.compareId?"selected":""}>${D()[id].name}</option>`;
  document.getElementById("cmp").innerHTML=html;
}
function refresh(){
  const m=D()[state.id];
  document.getElementById("title").textContent=m.name;
  document.getElementById("unit").textContent=m.unit;
  document.getElementById("source").textContent = state.source ? (t("source")+state.source) : "";
  document.getElementById("def-text").textContent = m.note || "";
  document.getElementById("foot").textContent = t("footHover");
  showView("series");
  buildGran();
  draw();
  renderStats();
  renderAnalysis();
}

document.getElementById("gran").addEventListener("click",e=>{
  const b=e.target.closest("button[data-g]"); if(!b) return;
  state.gran=b.dataset.g;
  document.querySelectorAll("#gran button").forEach(x=>x.classList.toggle("on",x.dataset.g===state.gran));
  draw();
});
document.getElementById("exp-series").onclick=exportSeries;
document.getElementById("tf").addEventListener("click",e=>{
  const b=e.target.closest("button[data-t]"); if(!b) return;
  state.transform=b.dataset.t;
  document.querySelectorAll("#tf button").forEach(x=>x.classList.toggle("on",x.dataset.t===state.transform));
  draw();
});
document.getElementById("cmp").addEventListener("change",e=>{
  state.compareId=e.target.value||null;
  document.getElementById("cmpmode").style.display = state.compareId ? "" : "none";
  draw();
});
document.getElementById("cmpmode").addEventListener("click",e=>{
  const b=e.target.closest("button[data-m]"); if(!b) return;
  state.compareMode=b.dataset.m;
  document.querySelectorAll("#cmpmode button").forEach(x=>x.classList.toggle("on",x.dataset.m===state.compareMode));
  draw();
});
const chart=document.getElementById("chart");
chart.addEventListener("pointermove",onMove);
chart.addEventListener("pointerleave",onLeave);
window.addEventListener("resize",()=>RENDER&&draw());

/* ---------- pages : la demarche / superviseur / recruteurs ---------- */
function pageShell(kicker,title,lead,bodyHtml){
  return `<div class="m-kicker">${kicker}</div><h2 class="m-title">${title}</h2>`
       + (lead?`<p class="m-lead">${lead}</p>`:"") + bodyHtml;
}
/* ---------- hero : l'escalier du taux directeur ---------- */
let HERO_PLAYED=false, heroRAF=0;
function heroHtml(){
  const fr=LANG!=="en";
  return `<section class="hero"><div class="hero-in">
    <h1 class="hero-h">${fr?"Pourquoi <span class=\"nw\">Bank Al-Maghrib</span> bouge son taux.":"Why <span class=\"nw\">Bank Al-Maghrib</span> moves its rate."}</h1>
    <div class="hero-fig"><span class="hero-num" id="hn">&nbsp;</span><span class="hero-cap"><b id="hd"></b><span id="hm"></span></span></div>
    <div class="stairwrap" id="stairwrap">
      <svg class="stair" viewBox="0 0 1000 300" preserveAspectRatio="none" role="img" aria-label="${fr?"Taux directeur de Bank Al-Maghrib depuis 2006":"Bank Al-Maghrib key rate since 2006"}">
        <defs><clipPath id="stc"><rect id="strect" x="0" y="-10" width="0" height="320"/></clipPath>
        <linearGradient id="stg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="var(--accent)" stop-opacity=".16"/><stop offset="1" stop-color="var(--accent)" stop-opacity="0"/></linearGradient></defs>
        <g id="stgrid"></g>
        <g clip-path="url(#stc)"><path id="starea" fill="url(#stg)" stroke="none"/><path id="stpath" fill="none" stroke="var(--ink)" stroke-width="2.6" vector-effect="non-scaling-stroke" stroke-linejoin="round"/></g>
      </svg>
      <div class="stdots" id="stdots"></div>
      <div class="stcur" id="stcur"></div>
    </div>
    <div class="stair-axis" id="staxis"></div>
    <div class="hero-foot">
      <div>
        <p class="hero-note">${fr?"Chaque point est une décision du Conseil. Glissez le curseur sur le graphique pour remonter le temps.":"Each dot is a Council decision. Move across the chart to travel through time."}</p>
        <div class="hero-key"><span><i></i>${fr?"Baisse":"Cut"}</span><span><i class="up"></i>${fr?"Hausse":"Hike"}</span></div>
      </div>
      <button class="m-cta" onclick="openIndex()">${fr?"Explorer les indicateurs":"Explore the indicators"}</button>
    </div>
    <p class="hero-disc">${fr?"Projet de recherche réalisé dans le cadre d'un stage chez BMCE Capital. Ce n'est pas une publication officielle de BMCE Capital ; les analyses engagent leur seul auteur.":"Research project carried out during an internship at BMCE Capital. This is not an official BMCE Capital publication; the analysis is the author's own."}</p>
  </div></section>`;
}
function initHero(){
  const m=D().directeur; if(!m) return;
  const fr=LANG!=="en", NB=String.fromCharCode(160);
  const pts=m.lines[0].points, keys=Object.keys(pts).sort(), vals=keys.map(k=>pts[k]), n=keys.length;
  const W=1000, H=300, lo=Math.min(...vals)-0.35, hi=Math.max(...vals)+0.35;
  const X=i=>i/(n-1)*W, Y=v=>H-(v-lo)/(hi-lo)*H;
  let d="M0 "+Y(vals[0]).toFixed(1); const moves=[];
  for(let i=1;i<n;i++){ if(vals[i]!==vals[i-1]){ d+=" H"+X(i).toFixed(1)+" V"+Y(vals[i]).toFixed(1); moves.push(i); } }
  d+=" H"+W;
  document.getElementById("stpath").setAttribute("d",d);
  document.getElementById("starea").setAttribute("d",d+" V"+H+" H0 Z");
  let g="";
  for(let v=Math.ceil(lo*2)/2; v<=hi; v+=0.5){ const y=Y(v).toFixed(1); g+=`<line x1="0" x2="${W}" y1="${y}" y2="${y}" stroke="var(--line)" stroke-width="1" vector-effect="non-scaling-stroke"/>`; }
  document.getElementById("stgrid").innerHTML=g;
  const y0=+keys[0].slice(0,4), y1=+keys[n-1].slice(0,4); let ax="";
  for(let y=Math.ceil(y0/4)*4; y<=y1; y+=4){ const i=keys.indexOf(y+"-01"); if(i<0) continue; ax+=`<span style="left:${(i/(n-1)*100).toFixed(2)}%">${y}</span>`; }
  document.getElementById("staxis").innerHTML=ax;
  document.getElementById("stdots").innerHTML=moves.map(i=>`<i class="mk ${vals[i]>vals[i-1]?"up":"dn"}" data-i="${i}" style="left:${(i/(n-1)*100).toFixed(2)}%;top:${(Y(vals[i])/H*100).toFixed(2)}%"></i>`).join("");
  const numEl=document.getElementById("hn"), capB=document.getElementById("hd"), capS=document.getElementById("hm"), cur=document.getElementById("stcur");
  const fmt2=v=>v.toLocaleString(locale(),{minimumFractionDigits:2,maximumFractionDigits:2})+NB+"%";
  const mlab=k=>{ const [yy,mm]=k.split("-").map(Number); return MONTHS()[mm-1]+" "+yy; };
  const lastDec=m.last_decision||(keys[n-1]+"-15");
  const rest=()=>{
    numEl.textContent=fmt2(vals[n-1]);
    capB.textContent=fr?"Taux en vigueur":"Rate in force";
    const dt=new Date(lastDec+"T12:00:00");
    capS.textContent=(fr?"après la dernière décision du fichier, le ":"after the last decision in the file, on ")+dt.toLocaleDateString(locale(),{day:"numeric",month:"long",year:"numeric"}).split(" ").join(NB);
    cur.classList.remove("on");
  };
  const show=i=>{
    numEl.textContent=fmt2(vals[i]); capB.textContent=mlab(keys[i]);
    const dv=i>0?Math.round((vals[i]-vals[i-1])*100):0;
    capS.textContent = dv>0 ? (fr?"Hausse de ":"Hike of ")+dv+(fr?" pb":" bp") : dv<0 ? (fr?"Baisse de ":"Cut of ")+(-dv)+(fr?" pb":" bp") : (fr?"Taux inchangé":"Unchanged");
    cur.style.left=(i/(n-1)*100)+"%"; cur.classList.add("on");
  };
  const dots=[...document.querySelectorAll("#stdots .mk")], rect=document.getElementById("strect");
  const reduce=window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches;
  let busy=false; cancelAnimationFrame(heroRAF);
  const finish=()=>{ rect.setAttribute("width",W); dots.forEach(x=>x.classList.add("on")); rest(); busy=false; };
  if(HERO_PLAYED||reduce){ finish(); }
  else {
    HERO_PLAYED=true; busy=true; const T=2800, t0=performance.now();
    const ease=p=>p<.5?4*p*p*p:1-Math.pow(-2*p+2,3)/2;
    const tick=now=>{
      const p=Math.min(1,(now-t0)/T), e=ease(p), i=Math.min(n-1,Math.round(e*(n-1)));
      rect.setAttribute("width",e*W); show(i);
      dots.forEach(x=>x.classList.toggle("on",+x.dataset.i<=i));
      if(p<1) heroRAF=requestAnimationFrame(tick); else finish();
    };
    heroRAF=requestAnimationFrame(tick);
  }
  const wrap=document.getElementById("stairwrap");
  wrap.addEventListener("pointermove",ev=>{ if(busy) return; const r=wrap.getBoundingClientRect(); const f=Math.max(0,Math.min(1,(ev.clientX-r.left)/r.width)); show(Math.round(f*(n-1))); });
  wrap.addEventListener("pointerleave",()=>{ if(!busy) rest(); });
}
function renderModel(){
  const fr = LANG!=="en";
  const body = fr ? `
      <div class="m-steps">
        <div class="m-step"><span class="m-num">01</span><b>Choisir les inputs</b><p>Sélectionner les indicateurs qui pèsent réellement sur la décision : ceux qui causent ou anticipent l'inflation à deux ans, et les canaux externes qui la pilotent au Maroc.</p></div>
        <div class="m-step"><span class="m-num">02</span><b>Chercher la data</b><p>Sourcer chaque input sur des sources primaires. Le périmètre suit le <b>Dispositif informationnel de Bank Al-Maghrib</b>, le document officiel qui recense les sources que la Banque utilise pour élaborer ses prévisions.</p></div>
        <div class="m-step"><span class="m-num">03</span><b>Analyser les mouvements</b><p>Pour chaque série : une définition complète, des statistiques descriptives, puis un commentaire des grands mouvements et de ce qui s'est passé dans le monde pour les provoquer.</p></div>
      </div>
      <div class="m-source">
        <div class="m-source-hd">Le fil conducteur</div>
        <p>Chaque rubrique de ce tableau de bord correspond à une ligne du <b>Dispositif informationnel de BAM</b>, organisé en trois blocs : environnement international, données monétaires et financières nationales, données économiques nationales. Ce document a servi à décider quoi chercher.</p>
      </div>
      <a class="m-doc" href="dispositif-informationnel-bam.pdf" target="_blank" rel="noopener">
        <span class="m-doc-ico">PDF</span>
        <span class="m-doc-txt"><b>Dispositif informationnel de Bank Al-Maghrib</b><span>Le document officiel qui recense les sources utilisées par BAM. Cliquez pour l'ouvrir ou le télécharger.</span></span>
        <span class="m-doc-cta">Ouvrir</span>
      </a>
      <div class="m-notes">
        <div class="m-notes-hd">Notes de méthode et limites</div>
        <ul>
          <li><b>Output gap reconstruit.</b> L'output gap n'est pas publié pour le Maroc. Je l'ai reconstruit selon les <b>trois méthodes du document de travail de Bank Al-Maghrib</b> (<a href="ref-output-gap-chafik-bam-2017.pdf" target="_blank" rel="noopener">Chafik, 2017</a>) : le filtre de Hodrick-Prescott, la fonction de production de Cobb-Douglas, et le modèle semi-structurel de Blagrave et al. (2015). Deux études marocaines détaillent chacune une de ces méthodes : le filtre HP (<a href="ref-output-gap-hp.pdf" target="_blank" rel="noopener">Bassite &amp; El Khattab</a>) et la fonction de production (<a href="ref-output-gap-fonction-production.pdf" target="_blank" rel="noopener">Hefnaoui &amp; Charfi, 2024</a>). C'est une estimation, pas une mesure directe.</li>
          <li><b>Le choix des inputs reste à consolider.</b> La sélection s'appuie pour l'instant sur une logique économique (retenir ce qui cause ou anticipe l'inflation à deux ans, écarter ce qui confirme trop tard ou fait doublon). Ce que je veux surtout comprendre, c'est comment Bank Al-Maghrib elle-même sélectionne et hiérarchise ses propres inputs.</li>
          <li><b>Sourcing primaire.</b> Chaque donnée a été récupérée directement à la source citée dans le Dispositif informationnel de BAM (HCP, Office des Changes, Bank Al-Maghrib, TGR, ainsi que FRED et le FMI pour l'environnement international), et non via des agrégateurs tiers.</li>
          <li><b>Le choix des inputs s'appuie sur le modèle de BAM elle-même.</b> Le <a href="https://www.bkam.ma/Politique-monetaire/Cadre-d-analyse-et-de-prevision/Dispositif-de-prevision" target="_blank" rel="noopener">Dispositif de prévision de Bank Al-Maghrib</a> décrit leur modèle central (semi-structurel, 4 blocs : croissance, inflation, secteur extérieur, politique monétaire). C'est la référence utilisée pour prioriser les inputs de ce tableau de bord, et elle a inspiré l'ajout du <b>taux d'intérêt réel</b> (taux directeur moins inflation sous-jacente), une variable de leur bloc politique monétaire, calculée ici à partir de données déjà présentes.</li>
          <li><b>Construit avec l'IA comme coach.</b> Ce site (recherche de sources, code, mise en forme) est réalisé avec l'aide de Claude, utilisé comme coach et facilitateur technique. Je n'aurais pas pu construire seul la partie technique. Les choix de fond, eux, restent les miens : quels inputs, quelles sources, quelles limites signaler.</li>
        </ul>
      </div>
      <p class="m-hint">Ouvre l'onglet « Indicateurs (inputs) » ci-dessus pour voir chaque série : sa définition, ses statistiques et l'analyse de ses mouvements.</p>` : `
      <div class="m-steps">
        <div class="m-step"><span class="m-num">01</span><b>Choose the inputs</b><p>Select the indicators that genuinely weigh on the decision: those that cause or anticipate inflation two years out, and the external channels that drive it in Morocco.</p></div>
        <div class="m-step"><span class="m-num">02</span><b>Source the data</b><p>Source every input from primary data. The scope follows Bank Al-Maghrib's <b>Information Framework</b>, the official document listing the sources the Bank uses to build its forecasts.</p></div>
        <div class="m-step"><span class="m-num">03</span><b>Analyse the moves</b><p>For every series: a complete definition, descriptive statistics, then a commentary on the major moves and what happened in the world to trigger them.</p></div>
      </div>
      <div class="m-source">
        <div class="m-source-hd">The thread running through it</div>
        <p>Every section of this dashboard maps to a line in BAM's <b>Information Framework</b>, organised in three blocks: international environment, domestic monetary and financial data, domestic economic data. This document decided what to go and find.</p>
      </div>
      <a class="m-doc" href="dispositif-informationnel-bam.pdf" target="_blank" rel="noopener">
        <span class="m-doc-ico">PDF</span>
        <span class="m-doc-txt"><b>Bank Al-Maghrib's Information Framework</b><span>The official document listing the sources BAM uses. Click to open or download it.</span></span>
        <span class="m-doc-cta">Open</span>
      </a>
      <div class="m-notes">
        <div class="m-notes-hd">Method notes and limitations</div>
        <ul>
          <li><b>Output gap, reconstructed.</b> The output gap is not published for Morocco. I reconstructed it following the <b>three methods of Bank Al-Maghrib's working paper</b> (<a href="ref-output-gap-chafik-bam-2017.pdf" target="_blank" rel="noopener">Chafik, 2017</a>): the Hodrick-Prescott filter, the Cobb-Douglas production function, and the semi-structural model of Blagrave et al. (2015). Two Moroccan studies each detail one of these methods: the HP filter (<a href="ref-output-gap-hp.pdf" target="_blank" rel="noopener">Bassite &amp; El Khattab</a>) and the production function (<a href="ref-output-gap-fonction-production.pdf" target="_blank" rel="noopener">Hefnaoui &amp; Charfi, 2024</a>). This is an estimate, not a direct measurement.</li>
          <li><b>The choice of inputs is still a work in progress.</b> The selection currently rests on economic reasoning (keep what causes or anticipates inflation two years out, drop what confirms too late or duplicates). What I most want to understand is how Bank Al-Maghrib itself selects and ranks its own inputs.</li>
          <li><b>Primary sourcing.</b> Every data point was pulled directly from the source cited in BAM's Information Framework (HCP, Office des Changes, Bank Al-Maghrib, TGR, plus FRED and the IMF for the international environment), never from third-party aggregators.</li>
          <li><b>Input selection is grounded in BAM's own model.</b> <a href="https://www.bkam.ma/Politique-monetaire/Cadre-d-analyse-et-de-prevision/Dispositif-de-prevision" target="_blank" rel="noopener">Bank Al-Maghrib's Forecasting Framework</a> describes their central model (semi-structural, 4 blocks: growth, inflation, external sector, monetary policy). It is the reference used to prioritise the inputs in this dashboard, and it directly inspired adding the <b>real interest rate</b> (key rate minus core inflation), a variable from their monetary policy block, computed here from data already available.</li>
          <li><b>Built with AI as a coach.</b> This site (sourcing, code, formatting) is made with the help of Claude, used as a coach and technical facilitator. I could not have built the technical side on my own. The substantive choices remain mine: which inputs, which sources, which limitations to flag.</li>
        </ul>
      </div>
      <p class="m-hint">Open the "Indicators (inputs)" tab above to see every series: its definition, statistics and the analysis of its moves.</p>`;
  document.getElementById("model").innerHTML = heroHtml() + '<div class="m-rest">' + subnavHtml() + pageShell(
    fr?"L'exercice":"The exercise",
    fr?"Les inputs de la décision de politique monétaire de Bank Al-Maghrib":"The inputs behind Bank Al-Maghrib's monetary policy decision",
    fr?"Construire la base de données qui alimente un modèle d'anticipation des décisions de taux de BAM (hausse, baisse ou statu quo). Trois étapes.":"Building the database that feeds a model anticipating BAM's rate decisions (hike, cut or hold). Three steps.",
    body) + '</div>';
  initHero();
}
/* ---------- navigation : 4 espaces (accueil, outils, modele, methodologie) + sous-navigation ---------- */
const NAV_GROUP={mission:"nav-home", desk:"nav-tools", pricer:"nav-tools", model:"nav-model", series:"nav-model", correlation:"nav-model", theory:"nav-model", method:"nav-method", supervisor:"nav-supervisor", recruiters:"nav-recruiters"};
function subnavItems(){
  const fr=LANG!=="en", g=NAV_GROUP[state.view];
  if(g==="nav-tools") return [["note",fr?"Note du matin":"Morning note"],["auctions",fr?"Adjudications":"Auctions"],["curve",fr?"Courbe, rich/cheap & E-Bond":"Curve, rich/cheap & E-Bond"],["carry",fr?"Portage & roll-down":"Carry & roll-down"],["liq",fr?"Liquidité":"Liquidity"],["pricer",fr?"Pricer obligataire":"Bond pricer"]]
    .map(([k,l])=>[k,l, state.view==="pricer" ? k==="pricer" : DKS.tab===k]);
  if(g==="nav-model") return [["model",fr?"Vue d'ensemble":"Overview"],["series",fr?"Indicateurs (inputs)":"Indicators (inputs)"],["correlation",fr?"Analyse de corrélation":"Correlation analysis"],["theory",fr?"Théorie du modèle":"Model theory"]]
    .map(([k,l])=>[k,l, state.view===k]);
  return [];
}
function subnavHtml(){
  const it=subnavItems(); if(!it.length) return "";
  return `<div class="seg subnav-seg">${it.map(([k,l,on])=>`<button type="button" data-sn="${k}" class="${on?"on":""}">${l}</button>`).join("")}</div>`;
}
function renderSubnav(){
  // sur la vue d'ensemble du modele, la sous-navigation est placee dans la page, sous le hero
  document.getElementById("subnav").innerHTML = state.view==="model" ? "" : subnavHtml();
}
function goSub(k){
  if(k==="pricer") selectPricer();
  else if(["note","curve","auctions","carry","liq"].includes(k)) selectDesk(k);
  else if(k==="model") selectModel();
  else if(k==="series") openIndex();
  else if(k==="correlation") selectCorrelation();
  else if(k==="theory") selectTheory();
}

/* ---------- page d'accueil ---------- */
function renderMission(){
  const fr=LANG!=="en";
  let live="";
  if(typeof DESK!=="undefined" && DESK){
    const t10=DESK.tenors.find(x=>x.key==="10y"), mo=DESK.monia[DESK.monia.length-1], nx=(DESK.meetings||[]).find(m=>m>=DESK.built);
    const cell=(k,v,s)=>`<div class="land-stat"><span>${k}</span><b>${v}</b><small>${s}</small></div>`;
    live=`<div class="land-live">`
      +(t10&&t10.level!=null?cell(fr?"Bon du Trésor 10 ans":"10y Treasury bond", prPct(t10.level), (fr?"courbe BAM du ":"BAM curve of ")+dkDate(DESK.asof)):"")
      +(mo?cell("MONIA", dkPctNum(mo.monia), (fr?"séance du ":"session of ")+dkDate(mo.date)):"")
      +cell(fr?"Taux directeur":"Policy rate", dkPctNum(DESK.policy.rate,2), fr?"Bank Al-Maghrib":"Bank Al-Maghrib")
      +(nx?cell(fr?"Prochain Conseil":"Next Council", dkDate(nx), "Bank Al-Maghrib"):"")
      +`</div>`;
  }
  const T = fr ? {
    kick:"Projet de stage, desk taux de BMCE Capital Markets",
    lead:"Les publications de Bank Al-Maghrib et du Trésor, rassemblées et transformées en outils prêts à l'emploi pour le desk taux marocain.",
    cta:"Lire la note du matin", cta2:"Voir les outils",
    toolsH:"Les outils", toolsP:"Chacun répond à une question que le desk se pose. Cliquez pour l'ouvrir.",
    tools:[
      ["note","Note du matin","Qu'est-ce qui a bougé ? Courbe, MONIA, adjudications et agenda, en une page à copier."],
      ["auctions","Adjudications","Que propose le Trésor à la prochaine séance, et comment s'est passée la dernière ?"],
      ["curve","Courbe et cotations","Quelles lignes sont chères ou bon marché par rapport à la courbe, et à quel prix cotent-elles ?"],
      ["carry","Portage et roll-down","Quelle ligne rapporte le plus à détenir si la courbe ne bouge pas ?"],
      ["liq","Liquidité","Combien le Trésor place-t-il sur le marché monétaire, et à quel taux ?"],
      ["pricer","Pricer obligataire","Quel est le prix et la sensibilité d'un titre, selon les formules de l'AMMC ?"]],
    more:[
      ["selectModel()","Modèle de prévision","Bank Al-Maghrib va-t-elle bouger son taux ? Les indicateurs, la théorie et un premier modèle, encore fragile : une recherche en cours, pas un signal.","Ouvrir le modèle"],
      ["selectMethod()","Méthodologie","D'où vient chaque chiffre, comment il est calculé et vérifié. Sources et documents à télécharger.","Lire la méthodologie"]],
    factsH:"À savoir",
    facts:[
      ["Sources","Publications officielles : Bank Al-Maghrib, Direction du Trésor, et FRED pour l'international."],
      ["Mise à jour","Automatique. Chaque page affiche la date de ses données."],
      ["Limites","Les taux de la courbe sont des taux de référence, pas des prix exécutables. Ce n'est pas une publication officielle de BMCE Capital."],
      ["Auteur","Marwane Benaddi (EDHEC, BBA3), pendant son stage, avec l'aide de Claude (IA) pour le code."]]
  } : {
    kick:"Internship project, rates desk at BMCE Capital Markets",
    lead:"Bank Al-Maghrib and Treasury publications, gathered and turned into ready-to-use tools for the Moroccan rates desk.",
    cta:"Read the morning note", cta2:"See the tools",
    toolsH:"The tools", toolsP:"Each one answers a question the desk asks. Click to open it.",
    tools:[
      ["note","Morning note","What moved? Curve, MONIA, auctions and calendar, on one page you can copy."],
      ["auctions","Auctions","What is the Treasury offering at the next session, and how did the last one go?"],
      ["curve","Curve and quotes","Which lines are rich or cheap against the curve, and where are they quoted?"],
      ["carry","Carry and roll-down","Which line earns the most if the curve does not move?"],
      ["liq","Liquidity","How much is the Treasury placing in the money market, and at what rate?"],
      ["pricer","Bond pricer","What are a security's price and sensitivity under the AMMC formulas?"]],
    more:[
      ["selectModel()","Forecast model","Will Bank Al-Maghrib move its rate? The indicators, the theory and a first model, still fragile: research in progress, not a signal.","Open the model"],
      ["selectMethod()","Methodology","Where every number comes from, how it is computed and checked. Sources and documents to download.","Read the methodology"]],
    factsH:"Good to know",
    facts:[
      ["Sources","Official publications: Bank Al-Maghrib, the Moroccan Treasury, and FRED for international data."],
      ["Updates","Automatic. Every page shows the date of its data."],
      ["Limits","Curve rates are reference rates, not executable prices. This is not an official BMCE Capital publication."],
      ["Author","Marwane Benaddi (EDHEC, BBA3), during his internship, with Claude (AI) helping on the code."]]
  };
  const tool=([k,title,q])=>`<a class="land-tool" href="#" onclick="goSub('${k}');return false;"><b>${title}</b><p>${q}</p></a>`;
  const more=([fn,title,desc,go])=>`<a class="land-card" href="#" onclick="${fn};return false;"><b>${title}</b><p>${desc}</p><span class="land-go">${go}</span></a>`;
  document.getElementById("mission").innerHTML = `<section class="hero land"><div class="hero-in">
      <div class="land-kick">${T.kick}</div>
      <h1 class="hero-h land-h">BMCE Capital Markets IP</h1>
      <p class="land-lead">${T.lead}</p>
      <div class="land-ctas"><button class="m-cta land-cta" onclick="selectDesk('note')">${T.cta}</button>
        <button class="land-cta2" onclick="document.getElementById('land-tools').scrollIntoView({behavior:'smooth'})">${T.cta2}</button></div>
      ${live}
    </div></section>
    <div class="m-rest page-in">
      <section id="land-tools"><h2 class="land-h2">${T.toolsH}</h2><p class="land-sub">${T.toolsP}</p>
        <div class="land-tools">${T.tools.map(tool).join("")}</div></section>
      <div class="land-cards">${T.more.map(more).join("")}</div>
      <div class="m-notes"><div class="m-notes-hd">${T.factsH}</div><dl class="land-facts">${T.facts.map(([k,v])=>`<div><dt>${k}</dt><dd>${v}</dd></div>`).join("")}</dl></div>
    </div>`;
}

/* ---------- page methodologie : catalogue des outils ---------- */
function renderMethod(){
  const fr=LANG!=="en";
  const BK="https://www.bkam.ma/fr/Marches/Principaux-indicateurs/";
  const U={
    ref: BK+"Marche-obligataire/Marche-des-bons-de-tresor/Marche-secondaire/Taux-de-reference-des-bons-du-tresor",
    adj: BK+"Marche-obligataire/Marche-des-bons-de-tresor/Marche-des-adjudications-des-bons-du-tresor/Resultats-des-emissions-de-bons-du-tresor",
    monia: BK+"Marche-monetaire/Indice-monia-moroccan-overnight-index-average",
    prev: "https://www.bkam.ma/Politique-monetaire/Cadre-d-analyse-et-de-prevision/Dispositif-de-prevision",
    fred: s=>"https://fred.stlouisfed.org/series/"+s,
    dtfe: "https://www.finances.gov.ma/fr/Pages/communiques.aspx"
  };
  const a=(l,u)=>`<a href="${u}" target="_blank" rel="noopener">${l}</a>`;
  const doc=(href,title,desc)=>`<a class="m-doc" href="${href}" target="_blank" rel="noopener"><span class="m-doc-ico">PDF</span><span class="m-doc-txt"><b>${title}</b><span>${desc}</span></span><span class="m-doc-cta">${fr?"Télécharger":"Download"}</span></a>`;
  const ul=xs=>`<ul>${xs.map(x=>`<li>${x}</li>`).join("")}</ul>`;
  let mtN=0;
  const tool=(num,title,go,goLab,what,method,sources,checks,update)=>`<section class="mt-card">
      <div class="mt-hd"><span class="land-num">${String(++mtN).padStart(2,"0")}</span><h3>${title}</h3><button type="button" class="btn" onclick="${go}">${goLab}</button></div>
      <p class="mt-what">${what}</p>
      <div class="mt-grid">
        <div><div class="mt-lab">${fr?"Méthode":"Method"}</div>${ul(method)}</div>
        <div><div class="mt-lab">Sources</div>${ul(sources)}
          ${checks.length?`<div class="mt-lab">${fr?"Vérifications":"Checks"}</div>${ul(checks)}`:""}
          <div class="mt-lab">${fr?"Mise à jour":"Updates"}</div><p class="mt-up">${update}</p></div>
      </div></section>`;
  const open=fr?"Ouvrir":"Open";
  const upd=fr?"Automatique, plusieurs fois par jour (voir « Automatisation et contrôles »).":"Automatic, several times a day (see \"Automation and checks\").";
  const fredL=["DGS2","DGS10","ECBDFR","DEXUSEU","DCOILBRENTEU"].map(s=>a(s,U.fred(s))).join(", ");
  const ammc=a(fr?"Circulaire AMMC, annexes du Livre II (PDF)":"AMMC circular, Book II annexes (PDF)","ammc-circulaire-annexes-livre-ii-2014.pdf");
  const tr=(typeof TRESOR!=="undefined" && TRESOR)?TRESOR:[];
  const trList=tr.length?`<details class="mt-det"><summary>${fr?`Les ${tr.length} communiqués d'émission du Trésor utilisés`:`The ${tr.length} Treasury issuance notices used`}</summary><ul>${tr.map(n=>`<li>${a((fr?"Séance du ":"Auction of ")+dkDate(n.seance)+(fr?", règlement le ":", settled ")+dkDate(n.settle),n.url)}</li>`).join("")}</ul></details>`:"";

  const T = fr ? [
    tool("01","Note du matin","selectDesk('note')",open,
      "Le résumé de la journée pour le desk : mouvements de la courbe BAM, MONIA, dernière adjudication, lignes rich/cheap, marchés internationaux et prochain Conseil de BAM.",
      ["Courbe BAM interpolée aux maturités standard (13, 26 et 52 semaines, 2, 5, 10, 15 et 20 ans) avec les règles du pricer, puis variations en points de base sur 1 jour, 1 semaine et 1 mois.",
       "Direction de la courbe : « quasi inchangée » si aucune maturité ne bouge d'au moins 1 pb, « légère » hausse ou baisse sous 3 pb, « contrastés » si des maturités bougent en sens opposés.",
       "MONIA comparé au dernier taux directeur de l'historique des décisions de BAM.",
       "Texte généré à partir des données, sans saisie manuelle. Hausses en vert, baisses en rouge."],
      [a("BAM : taux de référence des bons du Trésor",U.ref), a("BAM : indice MONIA",U.monia), a("BAM : résultats des émissions de bons du Trésor",U.adj), "FRED (Federal Reserve Bank of St. Louis) : "+fredL, "Calendrier 2026 des Conseils : communiqué de BAM du 16/12/2025."],
      [], upd),
    tool("02","Courbe et rich/cheap","selectDesk('curve')",open,
      "Repère les lignes de la courbe BAM qui s'écartent du reste de la courbe : au-dessus (cheap) ou en dessous (rich).",
      ["Chaque point de la courbe est ramené en taux actuariel base 365 (les points à moins d'un an, monétaires base 360, sont convertis comme dans le pricer).",
       "Ajustement de Nelson-Siegel : τ cherché sur une grille de 600 valeurs entre 0,1 et 10 ans, les β par moindres carrés ordinaires.",
       "Écart = taux observé − taux ajusté, en pb. Positif : cheap. Négatif : rich. Sous 1 pb : « sur la courbe ».",
       "z-score de chaque ligne contre son propre historique d'écarts (minimum 20 séances) ; « anomalie » si |z| ≥ 2."],
      [a("BAM : taux de référence des bons du Trésor",U.ref)],
      ["Paramètres retrouvés exactement sur une courbe synthétique.","Une ligne choquée de +10 pb ressort bien comme la plus cheap."], upd),
    tool("03","Adjudications du Trésor","selectDesk('auctions')",open,
      "La séance à venir (lignes offertes, cotations, dernier TMP), l'offre du Trésor (besoin annoncé et montant levé), puis les résultats de chaque adjudication depuis juin 2023 avec le TMP officiel de la DTFE.",
      ["Séance à venir : communiqué de séance de la DTFE (maturités, lignes assimilées, jouissance, 1er coupon, coupon couru), complété par la cotation E-Bond de la ligne, la courbe BAM à sa maturité résiduelle et l'historique officiel de la ligne.",
       "Offre du Trésor : besoin mensuel annoncé par la DTFE (fourchette) à côté du montant levé, par mois de règlement. Les deux ne coïncident pas toujours, aucun « reste à lever » n'en est déduit.",
       "TMP officiel : lu dans le résultat de la DTFE et affiché seulement si la ligne concorde avec celle de BAM (montant et prix moyen identiques).",
       "BAM publie un prix pied de coupon pour les lignes au-delà de 26 semaines : le taux est obtenu en ajoutant le coupon couru puis en résolvant la formule de l'annexe II.2.N de la circulaire AMMC qui correspond à la ligne.",
       "Coupon couru = coupon × jours depuis l'émission ou le coupon précédent / A, avec A = 366 si la période de coupon en cours contient un 29 février, 365 sinon.",
       "Dates d'émission tirées des communiqués du Trésor ; si une ligne récente n'y figure pas, son taux n'est pas calculé (n.d.) plutôt qu'estimé.",
       "Écart vs courbe = taux moyen − courbe BAM du dernier jour ouvré avant le règlement."],
      [a("DTFE : communiqués (séances, résultats, besoin mensuel)",U.dtfe), a("BAM : résultats des émissions de bons du Trésor",U.adj), "API officielle de Bank Al-Maghrib (adjudications), utilisée en secours si la page n'est pas joignable.", ammc+(fr?", annexe II.2.N (pp. 85 à 89)":""), trList],
      ["Chaque ligne servie du résultat DTFE concorde avec BAM (montant retenu et prix moyen).","Les coupons courus des communiqués de séance sont reproduits au centime, et les dates de 1er coupon publiées suivent la règle du site.","Les 50 coupons courus publiés par le Trésor reproduits au centime.","Somme des lignes égale au total publié par BAM, couverture ≥ 1, queue ≥ 0.","Chaque prix recalculé par le pricer au taux obtenu redonne le prix publié plus le coupon couru (écart < 10<sup>−8</sup>).","Contrôle externe : la ligne 11/10/2032 ressort à 3,275 % à l'adjudication du 16/11/2026, et BAM la publie à 3,280 % dans sa courbe du 27/11/2026."], upd),
    tool("","Cotations E-Bond Maroc","selectDesk('curve')",open,
      "Les meilleurs taux affichés chaque jour par les intermédiaires en valeurs du Trésor sur la plateforme E-Bond : la fourchette de chaque ligne mesure sa liquidité.",
      ["Lecture du communiqué quotidien de la DTFE : taux à la vente, taux à l'achat, montant minimum coté, par ligne (ISIN).",
       "Milieu de fourchette comparé au taux de la courbe BAM du même jour, et à la cotation d'une semaine plus tôt.",
       "La courbe de référence BAM correspond, sur la plupart des lignes, au milieu des cotations E-Bond."],
      [a("DTFE : cotations E-Bond (communiqués quotidiens)",U.dtfe)],
      ["Taux à la vente toujours inférieur ou égal au taux à l'achat, sur tout l'historique."], upd),
    tool("","Portage et roll-down","selectDesk('carry')",open,
      "Ce que rapporte chaque ligne de la courbe sur 1 ou 3 mois si la courbe ne bouge pas, et de combien son taux peut monter avant de perdre de l'argent.",
      ["Roll-down = taux à la maturité résiduelle − taux de la courbe à la maturité résiduelle moins l'horizon (interpolation du pricer, taux actuariels base 365).",
       "Portage = taux × jours/365 − financement × jours/360. Financement par défaut : MONIA, modifiable (coût de repo du desk).",
       "Rendement sur l'horizon ≈ portage + roll-down × duration modifiée ; point mort = rendement / duration.",
       "Duration modifiée avec le coupon de la ligne tiré des cotations E-Bond."],
      [a("BAM : taux de référence des bons du Trésor",U.ref), a("BAM : indice MONIA",U.monia), a("DTFE : cotations E-Bond",U.dtfe)],
      ["Duration modifiée comparée à la dérivée numérique du prix : écart inférieur à 10<sup>−5</sup> an."], upd),
    tool("","Liquidité du marché monétaire","selectDesk('liq')",open,
      "Les placements quotidiens des excédents du Trésor auprès des banques (montant, nature, taux), à côté du MONIA et du taux directeur.",
      ["Lecture de chaque communiqué de placement de la DTFE : règlement, échéance, durée, montant, taux moyen pondéré.",
       "Agrégation par jour de règlement : total placé, part en pension et en blanc, taux moyen pondéré par les montants.",
       "Les opérations de Bank Al-Maghrib ne sont pas encore intégrées (son API renvoie une réponse vide pour ce service)."],
      [a("DTFE : placements des excédents de trésorerie",U.dtfe), a("BAM : indice MONIA",U.monia)],
      ["La durée de chaque placement doit correspondre aux dates publiées : un communiqué incohérent est écarté."], upd),
    tool("04","Pricer obligataire","selectPricer()",open,
      "Prix, coupon couru et sensibilité d'un titre à taux fixe, avec un taux d'actualisation tiré de la courbe BAM ou saisi à la main.",
      ["Formules de l'annexe II.2.N de la circulaire AMMC : (1) maturité initiale ≤ 1 an ; (2) et (3) maturité résiduelle ≤ 1 an ; (4.1) ligne normale ; (4.2) et (4.3) ligne à premier coupon long.",
       "Interpolation linéaire de la courbe BAM, extrapolation linéaire au-delà du dernier point, courbe plate avant le premier, arrondi à 3 décimales, conversion monétaire/actuariel quand l'interpolation franchit un an.",
       "Sensibilité selon l'annexe II.2.M. Titres privés : prime de risque p (article II.2.35).",
       "A lu comme la période de coupon en cours : c'est la lecture qui reproduit au centime les 50 coupons courus du Trésor (la lecture « année civile » en manque 8)."],
      [ammc+", annexes II.2.N (pp. 85 à 89) et II.2.M (p. 84)", a("BAM : taux de référence des bons du Trésor",U.ref)],
      ["L'interpolation du pricer et celle du desk sont comparées sur plus de 270 000 points : aucun écart."], fr?"Courbe BAM mise à jour automatiquement ; le calcul se fait dans le navigateur.":""),
    tool("05","Modèle de prévision","selectModel()",open,
      "Anticiper les décisions de taux de Bank Al-Maghrib (hausse, baisse ou statu quo) à partir des indicateurs qu'elle suit elle-même.",
      ["Choix des inputs : le périmètre suit le Dispositif informationnel de BAM ligne par ligne, et les priorités suivent le modèle central de BAM (semi-structurel, 4 blocs).",
       "Output gap reconstruit selon les trois méthodes du document de travail de BAM (Chafik, 2017), car il n'est pas publié pour le Maroc.",
       "Analyse de corrélation : Pearson entre chaque input (pris le mois précédant chaque réunion) et la variation du taux directeur à cette réunion.",
       "Théorie du modèle : l'économie, la statistique et la validation nécessaires, chaque symbole défini avant usage."],
      [a("BAM : Dispositif de prévision",U.prev), a("HCP : banque de données statistiques","https://bds.hcp.ma"), a("Bank Al-Maghrib","https://www.bkam.ma"), a("Office des Changes","https://www.oc.gov.ma"), a("Trésorerie Générale du Royaume","https://www.tgr.gov.ma"), a("FRED","https://fred.stlouisfed.org"), a("FMI : World Economic Outlook","https://www.imf.org/en/Publications/WEO")],
      [], fr?"Séries rafraîchies chaque jour depuis leurs sources.":"")
  ] : [
    tool("01","Morning note","selectDesk('note')",open,
      "The desk's daily summary: BAM curve moves, MONIA, latest auction, rich/cheap lines, international markets and the next BAM Council.",
      ["BAM curve interpolated at standard tenors (13, 26 and 52 weeks, 2, 5, 10, 15 and 20 years) with the pricer's rules, then changes in basis points over 1 day, 1 week and 1 month.",
       "Curve direction: \"broadly unchanged\" if no tenor moves by 1 bp or more, \"slightly\" higher or lower under 3 bp, \"mixed\" if tenors move in opposite directions.",
       "MONIA compared with the latest policy rate in BAM's decision history.",
       "Text generated from the data, with no manual input. Rises in green, falls in red."],
      [a("BAM: Treasury bond reference rates",U.ref), a("BAM: MONIA index",U.monia), a("BAM: Treasury bond issuance results",U.adj), "FRED (Federal Reserve Bank of St. Louis): "+fredL, "2026 Council calendar: BAM press release of 16/12/2025."],
      [], upd),
    tool("02","Curve and rich/cheap","selectDesk('curve')",open,
      "Flags BAM curve lines that stand out from the rest of the curve: above it (cheap) or below it (rich).",
      ["Each curve point is converted to a 365-day actuarial rate (points under one year, money-market on a 360-day basis, are converted as in the pricer).",
       "Nelson-Siegel fit: τ searched on a grid of 600 values between 0.1 and 10 years, the βs by ordinary least squares.",
       "Residual = observed yield − fitted yield, in bp. Positive: cheap. Negative: rich. Under 1 bp: \"on the curve\".",
       "z-score of each line against its own residual history (minimum 20 sessions); \"anomaly\" if |z| ≥ 2."],
      [a("BAM: Treasury bond reference rates",U.ref)],
      ["Parameters recovered exactly on a synthetic curve.","A line shocked by +10 bp comes out as the cheapest."], upd),
    tool("03","Treasury auctions","selectDesk('auctions')",open,
      "The upcoming session (lines offered, quotes, last TMP), Treasury supply (announced need and amount raised), then the results of every auction since June 2023 with the DTFE's official TMP.",
      ["Upcoming session: the DTFE's session notice (tenors, reopened lines, start date, first coupon, accrued interest), plus the line's E-Bond quote, the BAM curve at its residual maturity and the line's official history.",
       "Treasury supply: monthly need announced by the DTFE (range) next to the amount raised, by settlement month. The two do not always match; no \"amount left to raise\" is inferred.",
       "Official TMP: read from the DTFE result and shown only if the line matches BAM's (same allotted amount and average price).",
       "BAM publishes a clean price for lines beyond 26 weeks: the yield is obtained by adding accrued interest and solving the formula of annex II.2.N of the AMMC circular that fits the line.",
       "Accrued interest = coupon × days since issue or the previous coupon / A, with A = 366 if the current coupon period contains a 29 February, 365 otherwise.",
       "Issue dates from the Treasury's notices; if a recent line is missing from them, its yield is not computed (n/a) rather than estimated.",
       "Spread to curve = average yield − the BAM curve of the last business day before settlement."],
      [a("DTFE: notices (sessions, results, monthly need)",U.dtfe), a("BAM: Treasury bond issuance results",U.adj), "Bank Al-Maghrib's official API (auctions), used as a fallback when the page is unreachable.", ammc+", annex II.2.N (pp. 85 to 89)", trList],
      ["Every allotted line in the DTFE result matches BAM (allotted amount and average price).","Accrued interest in the session notices is reproduced to the centime, and the published first-coupon dates follow the site's rule.","The Treasury's 50 published accrued coupons reproduced to the centime.","Line sums equal BAM's published total, cover ≥ 1, tail ≥ 0.","Every price repriced by the pricer at the computed yield returns the published price plus accrued interest (error < 10<sup>−8</sup>).","External check: the 11/10/2032 line comes out at 3.275% at the 16/11/2026 auction, and BAM publishes it at 3.280% in its 27/11/2026 curve."], upd),
    tool("","E-Bond Maroc quotes","selectDesk('curve')",open,
      "The best yields shown every day by the Treasury dealers on the E-Bond platform: each line's spread measures its liquidity.",
      ["Reads the DTFE's daily notice: offer yield, bid yield, minimum size quoted, per line (ISIN).",
       "Mid compared with the BAM curve rate on the same day, and with the quote one week earlier.",
       "On most lines, BAM's reference curve matches the mid of the E-Bond quotes."],
      [a("DTFE: E-Bond quotes (daily notices)",U.dtfe)],
      ["Offer yield always at or below the bid yield, over the whole history."], upd),
    tool("","Carry and roll-down","selectDesk('carry')",open,
      "What each curve line earns over 1 or 3 months if the curve does not move, and how far its yield can rise before losing money.",
      ["Roll-down = yield at the residual maturity − curve yield at the residual maturity minus the horizon (pricer interpolation, 365-day actuarial yields).",
       "Carry = yield × days/365 − funding × days/360. Default funding: MONIA, editable (the desk's repo cost).",
       "Horizon return ≈ carry + roll-down × modified duration; breakeven = return / duration.",
       "Modified duration with the line's coupon taken from the E-Bond quotes."],
      [a("BAM: Treasury bond reference rates",U.ref), a("BAM: MONIA index",U.monia), a("DTFE: E-Bond quotes",U.dtfe)],
      ["Modified duration compared with the numerical derivative of the price: gap below 10<sup>−5</sup> year."], upd),
    tool("","Money-market liquidity","selectDesk('liq')",open,
      "The Treasury's daily placements of excess cash with banks (amount, type, rate), next to MONIA and the policy rate.",
      ["Reads each DTFE placement notice: settlement, maturity, term, amount, weighted average rate.",
       "Aggregated by settlement day: total placed, repo vs unsecured, amount-weighted average rate.",
       "Bank Al-Maghrib's own operations are not integrated yet (its API returns an empty answer for that service)."],
      [a("DTFE: placements of excess cash",U.dtfe), a("BAM: MONIA index",U.monia)],
      ["Each placement's term must match the published dates: an inconsistent notice is discarded."], upd),
    tool("04","Bond pricer","selectPricer()",open,
      "Price, accrued interest and sensitivity of a fixed-rate security, with a discount rate from the BAM curve or entered by hand.",
      ["Formulas of annex II.2.N of the AMMC circular: (1) initial maturity ≤ 1 year; (2) and (3) residual maturity ≤ 1 year; (4.1) standard line; (4.2) and (4.3) long-first-coupon line.",
       "Linear interpolation of the BAM curve, linear extrapolation beyond the last point, flat before the first, rounded to 3 decimals, money-market/actuarial conversion when the interpolation crosses one year.",
       "Sensitivity per annex II.2.M. Private issuers: risk premium p (article II.2.35).",
       "A read as the current coupon period: the reading that reproduces the Treasury's 50 accrued coupons to the centime (the \"calendar year\" reading misses 8)."],
      [ammc+", annexes II.2.N (pp. 85 to 89) and II.2.M (p. 84)", a("BAM: Treasury bond reference rates",U.ref)],
      ["The pricer's interpolation and the desk's are compared on more than 270,000 points: no difference."], "BAM curve updated automatically; the calculation runs in the browser."),
    tool("05","Forecast model","selectModel()",open,
      "Anticipating Bank Al-Maghrib's rate decisions (hike, cut or hold) from the indicators it follows itself.",
      ["Choice of inputs: the scope follows BAM's Information Framework line by line, and priorities follow BAM's central model (semi-structural, 4 blocks).",
       "Output gap reconstructed with the three methods of BAM's working paper (Chafik, 2017), since it is not published for Morocco.",
       "Correlation analysis: Pearson between each input (taken the month before each meeting) and the change in the policy rate at that meeting.",
       "Model theory: the economics, statistics and validation needed, every symbol defined before use."],
      [a("BAM: Forecasting Framework",U.prev), a("HCP: statistical database","https://bds.hcp.ma"), a("Bank Al-Maghrib","https://www.bkam.ma"), a("Office des Changes","https://www.oc.gov.ma"), a("Trésorerie Générale du Royaume","https://www.tgr.gov.ma"), a("FRED","https://fred.stlouisfed.org"), a("IMF: World Economic Outlook","https://www.imf.org/en/Publications/WEO")],
      [], "Series refreshed daily from their sources.")
  ];
  const docs = fr ? [
    doc("ammc-circulaire-annexes-livre-ii-2014.pdf","Circulaire du CDVM (AMMC), annexes du Livre II, octobre 2014","Annexe II.2.N (pp. 85 à 89) : formules de prix des titres à taux fixe. Annexe II.2.M (p. 84) : sensibilité. Utilisée par le pricer et le calcul des taux d'adjudication."),
    doc("dispositif-informationnel-bam.pdf","Dispositif informationnel de Bank Al-Maghrib","Les sources que BAM utilise pour ses prévisions. Définit le périmètre des inputs du modèle."),
    doc("ref-output-gap-chafik-bam-2017.pdf","Output gap : document de travail de BAM (Chafik, 2017)","Les trois méthodes utilisées pour reconstruire l'output gap."),
    doc("ref-output-gap-hp.pdf","Output gap : filtre de Hodrick-Prescott (Bassite et El Khattab)","Étude marocaine détaillant la méthode du filtre HP."),
    doc("ref-output-gap-fonction-production.pdf","Output gap : fonction de production (Hefnaoui et Charfi, 2024)","Étude marocaine détaillant la méthode de la fonction de production.")
  ] : [
    doc("ammc-circulaire-annexes-livre-ii-2014.pdf","CDVM (AMMC) circular, Book II annexes, October 2014","Annex II.2.N (pp. 85 to 89): pricing formulas for fixed-rate securities. Annex II.2.M (p. 84): sensitivity. Used by the pricer and the auction yield calculation."),
    doc("dispositif-informationnel-bam.pdf","Bank Al-Maghrib's Information Framework","The sources BAM uses for its forecasts. Sets the scope of the model's inputs."),
    doc("ref-output-gap-chafik-bam-2017.pdf","Output gap: BAM working paper (Chafik, 2017)","The three methods used to reconstruct the output gap."),
    doc("ref-output-gap-hp.pdf","Output gap: Hodrick-Prescott filter (Bassite and El Khattab)","Moroccan study detailing the HP filter method."),
    doc("ref-output-gap-fonction-production.pdf","Output gap: production function (Hefnaoui and Charfi, 2024)","Moroccan study detailing the production function method.")
  ];
  const auto = fr ? [
    "<b>Collecte.</b> Le site de Bank Al-Maghrib refuse les serveurs de GitHub. Un Mac récupère donc la courbe, les adjudications et le MONIA trois fois par jour (7h, 12h et 18h30) et les envoie sur GitHub. Il lit aussi les communiqués PDF de la DTFE (qui n'a pas d'API) : chaque PDF est contrôlé avant d'être retenu.",
    "<b>Calcul et publication.</b> À chaque envoi, et chaque matin vers 7h30, GitHub Actions recalcule tous les outils et publie le site.",
    "<b>Tests bloquants.</b> Avant chaque publication, une série de tests vérifie les calculs (interpolation, coupons courus, formules AMMC, totaux d'adjudication, Nelson-Siegel). Si un seul test échoue, le site n'est pas mis à jour.",
    "<b>Pages BAM contrôlées.</b> Une page de BAM n'est acceptée que si elle correspond bien à la date demandée : une page d'erreur ne peut pas être prise pour un jour sans adjudication.",
    "<b>Limites connues.</b> La courbe et le MONIA dépendent du Mac (l'API courbe de BAM est figée depuis février 2025, et il n'existe pas d'API MONIA). Une nouvelle ligne émise par le Trésor doit être ajoutée au registre des communiqués pour que son taux d'adjudication soit calculé."
  ] : [
    "<b>Collection.</b> Bank Al-Maghrib's website refuses GitHub's servers. A Mac therefore fetches the curve, auctions and MONIA three times a day (7:00, 12:00 and 18:30) and sends them to GitHub. It also reads the DTFE's PDF notices (the DTFE has no API): every PDF is checked before being kept.",
    "<b>Computation and publishing.</b> On every upload, and every morning around 7:30, GitHub Actions recomputes every tool and publishes the site.",
    "<b>Blocking tests.</b> Before every publication, a test suite checks the calculations (interpolation, accrued coupons, AMMC formulas, auction totals, Nelson-Siegel). If a single test fails, the site is not updated.",
    "<b>Checked BAM pages.</b> A BAM page is only accepted if it matches the requested date: an error page cannot be mistaken for a day without an auction.",
    "<b>Known limits.</b> The curve and MONIA depend on the Mac (BAM's curve API has been frozen since February 2025, and there is no MONIA API). A new line issued by the Treasury must be added to the notice registry for its auction yield to be computed."
  ];
  document.getElementById("method").innerHTML = pageShell(
    fr?"Méthodologie":"Methodology",
    fr?"Comment chaque outil est construit":"How each tool is built",
    fr?"Le catalogue des outils du site : ce que fait chacun, la méthode, les sources (avec les liens) et les vérifications. Les documents de référence sont téléchargeables en bas de page.":"The catalogue of the site's tools: what each does, the method, the sources (with links) and the checks. The reference documents can be downloaded at the bottom of the page.",
    `<div class="mt-list">${T.join("")}</div>
     <section class="mt-card"><div class="mt-hd"><span class="land-num">${String(++mtN).padStart(2,"0")}</span><h3>${fr?"Automatisation et contrôles":"Automation and checks"}</h3></div>${ul(auto)}</section>
     <section class="pr-sec"><h3>${fr?"Documents à télécharger":"Documents to download"}</h3><div class="mt-docs">${docs.join("")}</div></section>
     <div class="m-notes"><div class="m-notes-hd">${fr?"Construit avec l'IA":"Built with AI"}</div><ul><li>${fr?"Le code de ce site est écrit avec l'aide de Claude (IA), utilisé comme coach et facilitateur technique. Les choix de méthode, les sources retenues et la vérification des chiffres restent les miens.":"This site's code is written with the help of Claude (AI), used as a coach and technical facilitator. The method choices, the sources kept and checking the numbers remain mine."}</li></ul></div>`);
}

function renderSupervisor(){
  const fr = LANG!=="en";
  const body = fr ? `
      <div class="m-source">
        <div class="m-source-hd">Le contexte</div>
        <p>BMCE Capital Markets IP contient le livrable de l'exercice que vous m'avez confié sur le desk Rates de BMCE Capital Markets : « choisir les inputs de la décision de politique monétaire de Bank Al-Maghrib ». Il documente chaque étape, de la donnée brute jusqu'à l'analyse, pour que le raisonnement soit vérifiable de bout en bout.</p>
        <p><b>À savoir avant de le lire :</b> ce site est construit avec l'aide de Claude (IA), utilisé comme coach et facilitateur technique, pour le sourcing des données et le code du site. Je n'aurais pas pu construire seul cette partie technique. C'est un projet où j'apprends activement, pas une démonstration de compétences techniques que je maîtriserais déjà seul.</p>
      </div>
      <div class="m-steps">
        <div class="m-step"><span class="m-num">1</span><b>Ce qu'on m'a demandé</b><p>Choisir les inputs, aller chercher la donnée à la source, puis analyser les mouvements avec des statistiques descriptives et le contexte macro.</p></div>
        <div class="m-step"><span class="m-num">2</span><b>Comment j'ai procédé</b><p>Le périmètre suit le Dispositif informationnel de BAM ligne par ligne. Chaque série est sourcée directement (HCP, BAM, Office des Changes, TGR, FRED, FMI), jamais via un agrégateur. Le choix des inputs et leur justification sont miens ; l'IA m'a aidé à trouver, extraire et coder les données.</p></div>
        <div class="m-step"><span class="m-num">3</span><b>Ce qui reste ouvert</b><p>Trois points sont signalés explicitement sur la page « Modèle de prévision » : la reconstruction de l'output gap, le choix des inputs encore à consolider, et le sourcing primaire. Je veux en discuter avec vous.</p></div>
      </div>
      <a class="m-cta" href="#" onclick="selectModel();return false;">Ouvrir la page « Modèle de prévision »</a>
      <div class="m-notes">
        <div class="m-notes-hd">Ce que je cherche comme retour</div>
        <ul>
          <li><b>Sur les inputs.</b> Est-ce que la logique de sélection tient ? Y a-t-il un input que BAM utilise en interne et que je n'ai pas identifié ?</li>
          <li><b>Sur les données manquantes.</b> Certaines rubriques du Dispositif informationnel restent sans donnée (anticipations d'inflation, conditions d'octroi du crédit) : avez-vous accès à ces séries ?</li>
          <li><b>Sur la suite.</b> La prochaine étape est de construire le modèle d'anticipation proprement dit sur cette base de données. Je suis preneur d'un cadrage sur la priorité entre rigueur statistique et lisibilité opérationnelle.</li>
        </ul>
      </div>
      <p class="m-hint">Toutes les séries, définitions et sources sont accessibles depuis l'onglet « Indicateurs » de la page Modèle de prévision.</p>` : `
      <div class="m-source">
        <div class="m-source-hd">Context</div>
        <p>BMCE Capital Markets IP holds the deliverable for the exercise assigned to me on the Rates desk at BMCE Capital Markets: "choose the inputs behind Bank Al-Maghrib's monetary policy decision." It documents every step, from raw data to analysis, so the reasoning can be checked end to end.</p>
        <p><b>Worth knowing before reading on:</b> this site is built with the help of Claude (AI), used as a coach and technical facilitator, for data sourcing and the site's code. I could not have built this technical side on my own. This is a project I am actively learning from, not a showcase of technical skills I already master solo.</p>
      </div>
      <div class="m-steps">
        <div class="m-step"><span class="m-num">1</span><b>What I was asked</b><p>Choose the inputs, source the data directly, then analyse the moves with descriptive statistics and macro context.</p></div>
        <div class="m-step"><span class="m-num">2</span><b>How I went about it</b><p>The scope follows BAM's Information Framework line by line. Every series is sourced directly (HCP, BAM, Office des Changes, TGR, FRED, IMF), never through an aggregator. The choice of inputs and their justification are mine; the AI helped me find, extract and code the data.</p></div>
        <div class="m-step"><span class="m-num">3</span><b>What is still open</b><p>Three points are flagged explicitly on the "Forecast model" page: the output-gap reconstruction, the input selection still being consolidated, and primary sourcing. I want to discuss these with you.</p></div>
      </div>
      <a class="m-cta" href="#" onclick="selectModel();return false;">Open the "Forecast model" page</a>
      <div class="m-notes">
        <div class="m-notes-hd">The feedback I am looking for</div>
        <ul>
          <li><b>On the inputs.</b> Does the selection logic hold up? Is there an input BAM uses internally that I have not identified?</li>
          <li><b>On missing data.</b> A few sections of the Information Framework still have no data attached (inflation expectations, credit-granting conditions): do you have access to those series?</li>
          <li><b>On next steps.</b> The next stage is building the actual anticipation model on top of this database. I would welcome guidance on prioritising statistical rigour versus operational readability.</li>
        </ul>
      </div>
      <p class="m-hint">Every series, definition and source is available from the "Indicators" tab of the Forecast model page.</p>`;
  document.getElementById("supervisor").innerHTML = pageShell(
    fr?"POUR MON MAÎTRE DE STAGE":"FOR MY SUPERVISOR",
    fr?"Le livrable de l'exercice « inputs de la décision BAM »":"The deliverable for the “BAM decision inputs” exercise",
    fr?"Préparé pendant mon stage sur le desk Rates de BMCE Capital Markets.":"Prepared during my internship on the Rates desk at BMCE Capital Markets.",
    body);
}
function renderRecruiters(){
  const fr = LANG!=="en";
  const badgesFr = ["Claude (IA, coach technique)","Python","pandas / NumPy","APIs HCP, BAM, FRED, FMI, TGR","GitHub Actions (refresh quotidien)","GitHub Pages"];
  const badgesEn = ["Claude (AI, technical coach)","Python","pandas / NumPy","HCP, BAM, FRED, IMF, TGR APIs","GitHub Actions (daily refresh)","GitHub Pages"];
  const badges = (fr?badgesFr:badgesEn).map(b=>`<span class="m-badge">${b}</span>`).join("");
  const body = fr ? `
      <div class="m-source">
        <div class="m-source-hd">À lire avant tout : comment c'est fait</div>
        <p>Ce site est construit avec l'aide de Claude (Anthropic), utilisé comme <b>coach et facilitateur technique</b> : recherche des sources, écriture du code du site, mise en forme des données. Je n'aurais pas pu construire seul la partie technique (le code, le pipeline de données). C'est un <b>projet où j'apprends</b>, pas une démonstration de maîtrise technique solo.</p>
        <p>Ce que je fais moi-même : cadrer le problème, choisir et justifier les inputs, décider quelles sources aller chercher, vérifier chaque donnée et chaque affirmation, et diriger l'outil IA avec exigence plutôt que de lui laisser décider à ma place.</p>
      </div>
      <div class="m-steps">
        <div class="m-step"><span class="m-num">1</span><b>Un vrai sujet macro</b><p>Anticiper les décisions de taux de Bank Al-Maghrib : un problème avec une vraie littérature (fonction de réaction, output gap) et de vraies contraintes de données, pas un exercice jouet.</p></div>
        <div class="m-step"><span class="m-num">2</span><b>Sourcing exigeant</b><p>Plus de 25 séries récupérées sur des sources primaires (API HCP, fichiers BAM, FRED, TGR, annuaires), jamais via des agrégateurs, avec vérification systématique.</p></div>
        <div class="m-step"><span class="m-num">3</span><b>Honnêteté sur les limites</b><p>Chaque série a une définition complète et, quand c'est pertinent, ses limites explicitement signalées. Idem pour la méthode : ce qui est solide, ce qui reste à consolider.</p></div>
      </div>
      <div class="m-badges">${badges}</div>
      <a class="m-cta" href="#" onclick="selectModel();return false;">Explorer les données</a>
      <div class="m-notes">
        <div class="m-notes-hd">À propos</div>
        <ul>
          <li>Marwane Benaddi, étudiant à l'EDHEC Business School (BBA3), pendant un stage de finance de marché sur le desk Rates de BMCE Capital Markets.</li>
          <li>La suite envisagée : explorer, toujours avec l'IA en coach, un modèle d'anticipation des décisions BAM. Ce n'est pas encore construit, et je serai transparent sur ce qui est de moi et ce qui vient de l'outil.</li>
        </ul>
      </div>` : `
      <div class="m-source">
        <div class="m-source-hd">Read this first: how it was made</div>
        <p>This site is built with the help of Claude (Anthropic), used as a <b>coach and technical facilitator</b>: sourcing the data, writing the site's code, formatting the data. I could not have built the technical side (the code, the data pipeline) on my own. This is a <b>project I am learning from</b>, not a solo technical-mastery showcase.</p>
        <p>What I do myself: frame the problem, choose and justify the inputs, decide which sources to go find, verify every data point and every claim, and direct the AI tool with rigour rather than let it decide for me.</p>
      </div>
      <div class="m-steps">
        <div class="m-step"><span class="m-num">1</span><b>A real macro subject</b><p>Anticipating Bank Al-Maghrib's rate decisions: a problem with a real literature (reaction function, output gap) and real data constraints, not a toy exercise.</p></div>
        <div class="m-step"><span class="m-num">2</span><b>Demanding sourcing</b><p>25+ series pulled from primary sources (HCP API, BAM files, FRED, TGR, yearbooks), never through aggregators, with systematic verification.</p></div>
        <div class="m-step"><span class="m-num">3</span><b>Honesty about limits</b><p>Every series carries a complete definition and, where relevant, its limitations flagged explicitly. Same for the method: what is solid, what is still a work in progress.</p></div>
      </div>
      <div class="m-badges">${badges}</div>
      <a class="m-cta" href="#" onclick="selectModel();return false;">Explore the data</a>
      <div class="m-notes">
        <div class="m-notes-hd">About</div>
        <ul>
          <li>Marwane Benaddi, EDHEC Business School student (BBA3), during a financial markets internship on the Rates desk at BMCE Capital Markets.</li>
          <li>Possible next step: exploring, still with AI as a coach, a model to anticipate BAM's decisions. It is not built yet, and I will be transparent about what is mine and what comes from the tool.</li>
        </ul>
      </div>`;
  document.getElementById("recruiters").innerHTML = pageShell(
    fr?"RECRUTEMENT":"RECRUITING",
    fr?"Un projet d'apprentissage en macro appliquée, construit avec l'IA":"A learning project in applied macro, built with AI",
    fr?"Ce que ce projet montre, et comment il a vraiment été fait.":"What this project shows, and how it was actually made.",
    body);
}

/* ---------- page correlation : classement Pearson + nuage de points ---------- */
function renderCorrelation(){
  const fr = LANG!=="en";
  const c = C();
  if(!state.corrId || !c.rows.find(r=>r.id===state.corrId)) state.corrId = c.rows.length ? c.rows[0].id : null;
  const nf=(x,d)=>x==null?(fr?"n.d.":"n/a"):x.toLocaleString(locale(),{minimumFractionDigits:d,maximumFractionDigits:d});
  const rowsHtml = c.rows.map((r,i)=>{
    const tLab = r.transform==="yoy" ? t("tfYoy") : t("tfLevel");
    return `<tr class="${r.id===state.corrId?'on':''}" data-cid="${r.id}">
      <td class="ct-rank">${i+1}</td>
      <td class="ct-name">${r.name}</td>
      <td>${tLab}</td>
      <td class="ct-r">${nf(r.r,3)}</td>
      <td>${r.n}</td>
    </tr>`;
  }).join("");
  const lead = fr
    ? `Corrélation de Pearson entre chaque input (échantillonné au mois précédant chaque réunion, jamais le mois de la réunion) et la variation du taux directeur BAM à cette réunion, sur ${c.n_meetings} réunions du Conseil depuis 2006 (dont ${c.n_moves} mouvements). Clique une ligne du tableau pour afficher son nuage de points.`
    : `Pearson correlation between each input (sampled the month before each meeting, never the meeting's own month) and the change in BAM's key rate at that meeting, across ${c.n_meetings} Council meetings since 2006 (${c.n_moves} of them a move). Click a table row to see its scatter plot.`;
  const body = `
    <div class="ct-wrap"><table class="ct"><thead><tr>
      <th>#</th><th>${fr?"Input":"Input"}</th><th>${fr?"Transformation":"Transform"}</th><th>Pearson r</th><th>n</th>
    </tr></thead><tbody id="corr-tbody">${rowsHtml}</tbody></table></div>
    <div class="scat-card" id="scat-card"></div>
    <div class="m-source">
      <div class="m-source-hd">${fr?"Méthode":"Method"}</div>
      <p>${fr
        ? "Pour chaque input, deux transformations sont testées (le niveau et la variation sur 12 mois), et celle qui donne la corrélation la plus forte en valeur absolue est retenue et affichée. La variable expliquée est la variation du taux directeur en points de base à chaque réunion (positive = hausse, négative = baisse, nulle = statu quo), pas une catégorie : c'est ce qui permet de calculer un vrai coefficient de Pearson sur deux variables continues."
        : "For each input, two transformations are tested (the level and the 1-year change), and whichever gives the stronger absolute correlation is kept and shown. The dependent variable is the change in the key rate in basis points at each meeting (positive = hike, negative = cut, zero = hold), not a category: that is what allows a proper Pearson coefficient on two continuous variables."}</p>
    </div>
    <div class="m-notes">
      <div class="m-notes-hd">${fr?"Limites":"Limitations"}</div>
      <ul>
        <li><b>${fr?"Un filtre, pas une preuve.":"A filter, not proof."}</b> ${fr?"Une corrélation élevée ne démontre pas la causalité et ne suffit pas à prédire une décision seule.":"A high correlation does not demonstrate causation and is not enough on its own to predict a decision."}</li>
        <li><b>${fr?"Petit échantillon.":"Small sample."}</b> ${fr?`Seulement ${c.n_moves} mouvements sur la période : les coefficients sont instables, surtout pour les inputs à faible n.`:`Only ${c.n_moves} moves over the whole period: the coefficients are unstable, especially for inputs with a low n.`}</li>
        <li><b>Pearson.</b> ${fr?"Mesure une relation linéaire et est sensible aux valeurs extrêmes ; une relation réelle mais non linéaire peut donner un r proche de zéro. Regarde toujours le nuage de points, pas seulement le chiffre.":"Measures a linear relationship and is sensitive to outliers; a real but non-linear relationship can show an r near zero. Always look at the scatter, not just the number."}</li>
        <li><b>${fr?"Colinéarité.":"Collinearity."}</b> ${fr?"Deux inputs corrélés à la décision peuvent aussi l'être entre eux (ex. inflation globale et sous-jacente) : dans un modèle, ils n'apportent pas un signal indépendant chacun.":"Two inputs correlated with the decision can also be correlated with each other (e.g. headline and core inflation): in a model, they do not each add independent signal."}</li>
      </ul>
    </div>`;
  document.getElementById("correlation").innerHTML = pageShell(
    fr?"ANALYSE":"ANALYSIS",
    fr?"Corrélation avec les décisions de BAM":"Correlation with BAM's decisions",
    lead, body);
  document.getElementById("corr-tbody").addEventListener("click", e=>{
    const tr=e.target.closest("tr[data-cid]"); if(!tr) return;
    state.corrId = tr.dataset.cid;
    document.querySelectorAll("#corr-tbody tr").forEach(x=>x.classList.toggle("on", x.dataset.cid===state.corrId));
    drawScatter();
  });
  drawScatter();
}
function drawScatter(){
  const fr = LANG!=="en";
  const row = C().rows.find(r=>r.id===state.corrId);
  const card = document.getElementById("scat-card");
  if(!row || !row.points.length){ card.innerHTML=""; return; }
  const pts = row.points;
  const SW=760, SH=380, SM={l:56, r:18, t:14, b:38};
  const xs=pts.map(p=>p.x), ys=pts.map(p=>p.y);
  let xmin=Math.min(...xs), xmax=Math.max(...xs), ymin=Math.min(...ys), ymax=Math.max(...ys);
  const xpad=(xmax-xmin)*0.08||1, ypad=(ymax-ymin)*0.12||10;
  xmin-=xpad; xmax+=xpad; ymin-=ypad; ymax+=ypad;
  if(ymin>0) ymin=0; if(ymax<0) ymax=0;
  const X=v=> SM.l+(v-xmin)/(xmax-xmin)*(SW-SM.l-SM.r);
  const Y=v=> SH-SM.b-(v-ymin)/(ymax-ymin)*(SH-SM.t-SM.b);
  const xticks=niceTicks(xmin,xmax,5), yticks=niceTicks(ymin,ymax,5);
  let svg = `<svg viewBox="0 0 ${SW} ${SH}" preserveAspectRatio="xMidYMid meet" style="display:block;width:100%;height:auto">`;
  for(const v of yticks){
    svg += `<line x1="${SM.l}" x2="${SW-SM.r}" y1="${Y(v).toFixed(1)}" y2="${Y(v).toFixed(1)}" stroke="var(--line)" stroke-width="1"/>`;
    svg += `<text x="${SM.l-9}" y="${(Y(v)+4).toFixed(1)}" text-anchor="end" font-size="11" fill="var(--muted)">${v.toLocaleString(locale())}</text>`;
  }
  for(const v of xticks){
    svg += `<line x1="${X(v).toFixed(1)}" x2="${X(v).toFixed(1)}" y1="${SM.t}" y2="${SH-SM.b}" stroke="var(--line)" stroke-width="1" stroke-dasharray="2 4"/>`;
    svg += `<text x="${X(v).toFixed(1)}" y="${SH-SM.b+18}" text-anchor="middle" font-size="11" fill="var(--muted)">${v.toLocaleString(locale())}</text>`;
  }
  if(ymin<0&&ymax>0) svg += `<line x1="${SM.l}" x2="${SW-SM.r}" y1="${Y(0).toFixed(1)}" y2="${Y(0).toFixed(1)}" stroke="var(--muted)" stroke-width="1.2"/>`;
  const n=pts.length, mx=xs.reduce((a,b)=>a+b,0)/n, my=ys.reduce((a,b)=>a+b,0)/n;
  let num=0, den=0;
  for(let i=0;i<n;i++){ num+=(xs[i]-mx)*(ys[i]-my); den+=(xs[i]-mx)*(xs[i]-mx); }
  if(den>0){
    const slope=num/den, b0=my-slope*mx;
    svg += `<line x1="${X(xmin).toFixed(1)}" x2="${X(xmax).toFixed(1)}" y1="${Y(b0+slope*xmin).toFixed(1)}" y2="${Y(b0+slope*xmax).toFixed(1)}" stroke="var(--accent)" stroke-width="1.6" stroke-dasharray="5 4" opacity="0.7"/>`;
  }
  for(const p of pts){
    const col = p.y>0 ? "#2e9e6b" : p.y<0 ? "#c0392b" : "#9aa2ad";
    svg += `<circle cx="${X(p.x).toFixed(1)}" cy="${Y(p.y).toFixed(1)}" r="4.5" fill="${col}" fill-opacity="0.82" stroke="#fff" stroke-width="1"/>`;
  }
  svg += `</svg>`;
  const nf=(x,d)=>x==null?(fr?"n.d.":"n/a"):x.toLocaleString(locale(),{minimumFractionDigits:d,maximumFractionDigits:d});
  const tLab = row.transform==="yoy" ? t("tfYoy") : t("tfLevel");
  card.innerHTML = `
    <div class="scat-hd">
      <h3>${row.name} <span style="color:var(--muted);font-weight:400">(${tLab}, ${row.unit})</span></h3>
      <span class="scat-r">r = ${nf(row.r,3)} &middot; n = ${row.n}</span>
    </div>
    <div class="scat-legend">
      <span><i style="background:#2e9e6b"></i>${fr?"Hausse du taux":"Rate hike"}</span>
      <span><i style="background:#9aa2ad"></i>${fr?"Statu quo":"Hold"}</span>
      <span><i style="background:#c0392b"></i>${fr?"Baisse du taux":"Rate cut"}</span>
    </div>
    ${svg}
    <div style="text-align:center;font-size:11px;color:var(--muted);padding:4px 0 10px;">${
      fr ? `y = variation du taux directeur (points de base) &middot; x = ${row.name} (${tLab})`
         : `y = key rate change (basis points) &middot; x = ${row.name} (${tLab})`}</div>`;
}
function goTheory(id){ const el=document.getElementById("th-"+id); if(el) el.scrollIntoView({behavior:"smooth",block:"start"}); }
function renderTheory(){
  const th = LANG==="en" ? THEORY_EN : THEORY_FR;
  const chip = s => s.title.split(":")[0];
  const toc = '<div class="th-toc">' + th.sections.map(s=>`<button class="th-chip" onclick="goTheory('${s.id}')">${chip(s)}</button>`).join("") + '</div>';
  const body = th.sections.map(s=>`<section class="th-sec" id="th-${s.id}"><h3>${s.title}</h3>${s.html}</section>`).join("");
  document.getElementById("theory").innerHTML = pageShell(th.kicker, th.title, th.lead, toc + body);
}
function setLang(lang){
  LANG=lang;
  try{ localStorage.setItem("dl_lang", lang); }catch(e){}
  applyChromeText();
  buildNav(); syncNav();
  if(state.view==="mission") renderMission();
  else if(state.view==="model") renderModel();
  else if(state.view==="method") renderMethod();
  else if(state.view==="supervisor") renderSupervisor();
  else if(state.view==="recruiters") renderRecruiters();
  else if(state.view==="correlation") renderCorrelation();
  else if(state.view==="theory") renderTheory();
  else if(state.view==="pricer") renderPricer();
  else if(state.view==="desk") renderDesk();
  else if(state.view==="series" && state.id){ refresh(); }
}
document.getElementById("langtoggle").addEventListener("click",e=>{
  const b=e.target.closest("button[data-lang]"); if(!b) return;
  if(b.dataset.lang!==LANG) setLang(b.dataset.lang);
});

document.getElementById("ix-close").addEventListener("click",closeIndex);
document.getElementById("ix-q").addEventListener("input",filterIndex);
document.getElementById("ix-q").addEventListener("keydown",e=>{ if(e.key==="Enter"){ const f=document.querySelector("#ix-body .ix-item:not([hidden])"); if(f) f.click(); } });
document.getElementById("prev").addEventListener("click",()=>stepSeries(-1));
document.getElementById("next").addEventListener("click",()=>stepSeries(1));
document.addEventListener("keydown",e=>{
  const typing=/^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName);
  const open=document.getElementById("index").classList.contains("open");
  if(e.key==="Escape") closeIndex();
  else if(e.key==="/" && !typing){ e.preventDefault(); openIndex(); }
  else if(!typing && !open && state.view==="series"){ if(e.key==="ArrowRight") stepSeries(1); else if(e.key==="ArrowLeft") stepSeries(-1); }
});
document.addEventListener("click",e=>{ const b=e.target.closest("button[data-sn]"); if(b) goSub(b.dataset.sn); });
applyChromeText();
buildNav(); selectMission();   // on ouvre sur la page d'accueil
</script>
</body>
</html>
"""


def write_features(data):
    """Matrice de features alignee au mensuel (forward-fill des series moins frequentes) -> public/features.csv.
    Note : simple forward-fill (valeur connue des la periode) ; l'ajustement point-in-time
    (decalage par date de publication) viendra plus tard."""
    import csv as _csv

    def idx(ym):
        y, m = ym.split("-"); return int(y) * 12 + int(m) - 1

    cols = []  # (nom_colonne, points)
    for d in data.values():
        for L in d["lines"]:
            nm = d["name"] + (f" ({L['label']})" if len(d["lines"]) > 1 else "")
            cols.append((nm, L["points"]))

    allk = [k for _, pts in cols for k in pts]
    lo, hi = min(map(idx, allk)), max(map(idx, allk))
    months = [f"{(lo + i)//12:04d}-{((lo + i) % 12) + 1:02d}" for i in range(hi - lo + 1)]

    aligned = {}
    for nm, pts in cols:
        keys = sorted(pts, key=idx)
        first, last = idx(keys[0]), idx(keys[-1])
        col, ptr, cur = [], 0, None
        for i in range(lo, hi + 1):
            if i < first or i > last:
                col.append(""); continue
            while ptr < len(keys) and idx(keys[ptr]) <= i:
                cur = pts[keys[ptr]]; ptr += 1
            col.append(cur if cur is not None else "")
        aligned[nm] = col

    with open(DEST / "features.csv", "w", newline="", encoding="utf-8") as f:
        w = _csv.writer(f)
        w.writerow(["Date"] + [nm for nm, _ in cols])
        for i, ym in enumerate(months):
            w.writerow([ym] + [aligned[nm][i] for nm, _ in cols])
    print(f"features.csv : {len(months)} mois x {len(cols)} colonnes")


# Inputs testes dans l'analyse de correlation : (id dataset, label de courbe ou None pour la courbe principale).
CORR_INPUTS = [
    ("inflation", "Inflation globale"), ("inflation", "Sous-jacente (core)"), ("pib", None),
    ("output_gap_q", None), ("tuc", None), ("monia", None), ("m3", "M3"), ("brent", None),
    ("eurusd", None), ("bce", "Depot"), ("fed", None), ("infl_ze", None), ("infl_us", None),
    ("food", None), ("gepu", None), ("commerce", "Solde commercial"),
    ("travail", "Taux de chômage"), ("debiteurs", "Taux global"), ("capi", None),
    ("depots", "Dépôts à 12 mois"), ("icm", None), ("ipai", "IPAI global"), ("real_rate", None),
]


def analyze_correlations(data):
    """Pearson r entre chaque input candidat et la variation (en points de base) du taux directeur
    a chaque reunion du Conseil. Point-in-time strict : la valeur de l'input prise est celle du mois
    precedant la reunion (jamais le mois de la reunion elle-meme, pour eviter le look-ahead). Teste le
    niveau et la variation sur 12 mois de l'input, garde la transformation la plus correlee. Renvoie
    aussi les points bruts (x=input, y=variation en pb) pour le nuage de points cote client."""
    import csv as _csv
    import math
    rows = [(r["date"], float(r["taux"])) for r in _csv.DictReader(open(DECISIONS_FILE, encoding="utf-8"))]
    rows.sort()
    # (mois de la reunion, variation du taux directeur en points de base a cette reunion)
    meetings = [(rows[i][0][:7], round((rows[i][1] - rows[i - 1][1]) * 100)) for i in range(1, len(rows))]
    ys_bps = [d for _, d in meetings]

    def monthly_ff(points):
        s = pd.Series({pd.Period(k, "M"): v for k, v in points.items()}).sort_index()
        idx = pd.period_range(s.index.min(), s.index.max(), freq="M")
        return s.reindex(idx).ffill()

    def val_at(s, ym, lag=1):
        return s.get(pd.Period(ym, "M") - lag, np.nan)

    def pearson_r(xs, ys):
        pairs = [(x, y) for x, y in zip(xs, ys) if x is not None and not (isinstance(x, float) and math.isnan(x))]
        if len(pairs) < 8:
            return None, len(pairs)
        xa = np.array([p[0] for p in pairs]); ya = np.array([p[1] for p in pairs])
        if xa.std() == 0 or ya.std() == 0:
            return None, len(pairs)
        return float(np.corrcoef(xa, ya)[0, 1]), len(pairs)

    rows_out = []
    for did, lab in CORR_INPUTS:
        ds = data.get(did)
        if not ds:
            continue
        line = (next((L for L in ds["lines"] if L["label"] == lab), None) if lab
                else max(ds["lines"], key=lambda L: len(L["points"])))
        if not line:
            continue
        s = monthly_ff(line["points"])
        lvl = [val_at(s, ym) for ym, _ in meetings]
        dlt = [val_at(s, ym) - val_at(s, ym, 13) for ym, _ in meetings]
        r_lvl, n_lvl = pearson_r(lvl, ys_bps)
        r_dlt, n_dlt = pearson_r(dlt, ys_bps)
        if r_dlt is not None and (r_lvl is None or abs(r_dlt) >= abs(r_lvl)):
            transform, r, n, xs = "yoy", r_dlt, n_dlt, dlt
        else:
            transform, r, n, xs = "level", r_lvl, n_lvl, lvl
        if r is None:
            continue
        pts = [{"x": round(float(x), 4), "y": y} for x, y in zip(xs, ys_bps)
                if x is not None and not (isinstance(x, float) and math.isnan(x))]
        rows_out.append({"id": did, "lab": lab, "name": ds["name"] + (f" ({lab})" if lab else ""),
                          "unit": ds["unit"], "transform": transform, "r": round(r, 3),
                          "n": n, "points": pts})
    rows_out.sort(key=lambda o: abs(o["r"]), reverse=True)
    n_moves = sum(1 for v in ys_bps if v != 0)
    return {"rows": rows_out, "n_meetings": len(meetings), "n_moves": n_moves}


def translate_corr(corr, data_en):
    """Traduit uniquement l'affichage (nom, unite) d'une analyse de correlation deja calculee,
    en reutilisant les MEMES lignes/points/r que la version francaise (pas de recalcul, donc pas
    de risque de desynchronisation entre langues)."""
    out_rows = []
    for row in corr["rows"]:
        ds_en = data_en.get(row["id"])
        if ds_en:
            lab_en = LABEL_EN.get(row["lab"], row["lab"]) if row["lab"] else None
            name = ds_en["name"] + (f" ({lab_en})" if lab_en else "")
            unit = ds_en["unit"]
        else:
            name, unit = row["name"], row["unit"]
        out_rows.append({**row, "name": name, "unit": unit})
    return {"rows": out_rows, "n_meetings": corr["n_meetings"], "n_moves": corr["n_moves"]}


def translate_data(data):
    """Deep copy de `data` avec name/unit/note/narrative/labels de courbe traduits en anglais.
    Fallback silencieux sur le francais si une traduction manque (jamais de texte casse)."""
    import copy
    out = copy.deepcopy(data)
    for did, ds in out.items():
        ds["name"] = NAME_EN.get(did, ds["name"])
        ds["unit"] = UNIT_EN.get(ds["unit"], ds["unit"])
        ds["group"] = GROUP_EN.get(ds["group"], ds["group"])
        ds["section"] = SECTION_EN.get(ds["section"], ds["section"])
        ds["note"] = NOTES_EN.get(did, ds.get("note", ""))
        ds["narrative"] = NARRATIVES_EN.get(did, ds.get("narrative", ""))
        for L in ds["lines"]:
            L["label"] = LABEL_EN.get(L["label"], L["label"])
        if ds.get("stats") and ds["stats"].get("main_label"):
            ds["stats"]["main_label"] = LABEL_EN.get(ds["stats"]["main_label"], ds["stats"]["main_label"])
    return out


def translate_taxonomy(taxo):
    out = []
    for sec in taxo:
        topics = []
        for t in sec["topics"]:
            topics.append({"name": TOPIC_NAME_EN.get(t["name"], t["name"]),
                            "source": TOPIC_SOURCE_EN.get(t["source"], t["source"]),
                            "ids": t["ids"]})
        out.append({"section": SECTION_EN.get(sec["section"], sec["section"]), "topics": topics})
    return out


def load_courbe_bam():
    """Courbe de reference des bons du Tresor (BAM, page publique). Dernier jour ouvre disponible,
    sinon dernier cache data/courbe_bam_latest.json. Points : echeance, taux (%), date de valeur."""
    import html as _h
    import re as _re
    from datetime import date as _d, timedelta as _td
    cache = DATADIR / "courbe_bam_latest.json"
    url = ("https://www.bkam.ma/fr/Marches/Principaux-indicateurs/Marche-obligataire/Marche-des-bons-de-tresor/"
           "Marche-secondaire/Taux-de-reference-des-bons-du-tresor")
    for k in range(0, 15):
        jour = _d.today() - _td(days=k)
        if jour.weekday() >= 5:
            continue
        try:
            r = requests.get(url, params={"date": jour.strftime("%d/%m/%Y"), "block": "e1d6b9bbf87f86f8ba53e8518e882982"},
                             headers={"User-Agent": "Mozilla/5.0"}, timeout=15)
            m = _re.search(r'<table[^>]*dynamic_contents_ref_12.*?</table>', r.text, _re.S)
            if not m:
                continue
            pts = []
            for row in _re.findall(r"<tr[^>]*>(.*?)</tr>", m.group(0), _re.S):
                cells = [_h.unescape(_re.sub(r"<[^>]+>", "", c)).replace("\xa0", " ").strip()
                         for c in _re.findall(r"<td[^>]*>(.*?)</td>", row, _re.S)]
                if len(cells) < 4 or cells[0] == "Total":
                    continue
                num = _re.search(r"-?\d+(?:[.,]\d+)?", cells[2])
                if not num:
                    continue
                pts.append({"echeance": cells[0], "taux": float(num.group(0).replace(",", ".")), "date_valeur": cells[3]})
            if pts:
                out = {"date": jour.isoformat(), "points": pts}
                cache.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
                print(f"{'Courbe BAM (pricer)':<30} {len(pts)} points  ({jour.isoformat()})")
                return out
        except Exception:
            continue
    if cache.exists():
        print("Courbe BAM : cache utilise")
        return json.loads(cache.read_text(encoding="utf-8"))
    return {"date": None, "points": []}


def _b64(path):
    import base64
    return base64.b64encode(Path(path).read_bytes()).decode("ascii")


def _last_decision_date():
    import csv as _c
    return [r["date"] for r in _c.DictReader(open(DECISIONS_FILE, encoding="utf-8"))][-1]


def decision_counts():
    import csv as _c
    rows = [(r["date"], float(r["taux"])) for r in _c.DictReader(open(DECISIONS_FILE, encoding="utf-8"))]
    d = [rows[i][1] - rows[i - 1][1] for i in range(1, len(rows))]
    hikes = sum(1 for x in d if x > 0)
    cuts = sum(1 for x in d if x < 0)
    holds = len(d) - hikes - cuts
    moves = [x for x in d if x != 0]
    pairs = len(moves) - 1
    same = sum(1 for i in range(1, len(moves)) if (moves[i] > 0) == (moves[i - 1] > 0))
    return {"N": len(d), "MOVES": hikes + cuts, "HIKES": hikes, "CUTS": cuts, "HOLDS": holds,
            "HOLDPCT": round(100 * holds / len(d)), "LAST": rows[-1][0],
            "PAIRS": pairs, "SAME": same, "SAMEPCT": round(100 * same / pairs)}


def tresor_notices():
    """Communiques d'emission du Tresor utilises par le registre des lignes (liens affiches sur la page Methodologie)."""
    try:
        n = json.loads((DATADIR / "tresor_communiques.json").read_text(encoding="utf-8"))["notices"]
        return [{"seance": x["seance"], "settle": x["settle"], "url": x["url"]} for x in sorted(n, key=lambda x: x["settle"])]
    except Exception as e:
        print(f"Communiques du Tresor : indisponibles ({e!r})")
        return []


def build_desk_data():
    """Desk taux (desk.py). Taux directeur = derniere decision de data/Decisions_BAM.csv. Ne casse jamais le build."""
    import csv as _c
    from desk import build_desk
    try:
        last = list(_c.DictReader(open(DECISIONS_FILE, encoding="utf-8")))[-1]
        return build_desk({"date": last["date"], "rate": float(last["taux"])}, fred_key=API_KEY)
    except Exception as e:
        print(f"Desk : ECHEC ({e!r}), section desactivee")
        return None


def main():
    DEST.mkdir(parents=True, exist_ok=True)
    data = build_data()
    data_en = translate_data(data)
    taxo_en = translate_taxonomy(TAXONOMY)
    corr = analyze_correlations(data)
    corr_en = translate_corr(corr, data_en)
    counts = decision_counts()
    curve = load_courbe_bam()
    desk_data = build_desk_data()
    theory = build_theory(counts)
    html = (HTML
            .replace("__DATA__", json.dumps(data, ensure_ascii=False))
            .replace("__DATA_EN__", json.dumps(data_en, ensure_ascii=False))
            .replace("__TAXO__", json.dumps(TAXONOMY, ensure_ascii=False))
            .replace("__TAXO_EN__", json.dumps(taxo_en, ensure_ascii=False))
            .replace("__CORR__", json.dumps(corr, ensure_ascii=False))
            .replace("__CORR_EN__", json.dumps(corr_en, ensure_ascii=False))
            .replace("__THEORY_FR__", json.dumps(theory["fr"], ensure_ascii=False))
            .replace("__THEORY_EN__", json.dumps(theory["en"], ensure_ascii=False))
            .replace("__CURVE__", json.dumps(curve, ensure_ascii=False))
            .replace("__DESK__", json.dumps(desk_data, ensure_ascii=False))
            .replace("__TRESOR__", json.dumps(tresor_notices(), ensure_ascii=False))
            .replace("/*__PRICER__*/", (ROOT / "pricer.js").read_text(encoding="utf-8"))
            .replace("/*__DESK_JS__*/", (ROOT / "desk.js").read_text(encoding="utf-8"))
            .replace("__LOGO_W__", _b64(ASSETS / "bmce-capital-logo-white.png"))
            .replace("__LOGO_D__", _b64(ASSETS / "bmce-capital-logo-dark.png")))
    if "\u2014" in html:
        raise SystemExit("Em dash detecte dans la page generee : interdit.")
    FICHIER.write_text(html, encoding="utf-8")
    write_features(data)
    # Documents servis en telechargement depuis la page "La demarche".
    docs = {
        "Dispositif_informationnel_BAM.pdf": "dispositif-informationnel-bam.pdf",
        "ref_output_gap_hp.pdf": "ref-output-gap-hp.pdf",
        "ref_output_gap_fonction_production.pdf": "ref-output-gap-fonction-production.pdf",
        "ref_output_gap_chafik2017.pdf": "ref-output-gap-chafik-bam-2017.pdf",
        "AMMC_circulaire_annexes_livre2_oct2014.pdf": "ammc-circulaire-annexes-livre-ii-2014.pdf",
    }
    for src_name, dest_name in docs.items():
        src = DATADIR / src_name
        if src.exists():
            shutil.copy(src, DEST / dest_name)
    print(f"\nOK -> {FICHIER}")


if __name__ == "__main__":
    main()
