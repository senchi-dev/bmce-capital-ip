"""Fraicheur des donnees : dit ce qui est en retard. Code de sortie 1 si au moins une source est trop ancienne.
Utilise par la synchro du Mac (notification) et par la CI apres le deploiement (le run echoue : GitHub envoie un mail).

Les seuils sont larges expres : week-ends et jours feries ne doivent pas declencher d'alerte."""
import json
import sys
from datetime import date
from pathlib import Path

import bam_series

DATA = Path(__file__).resolve().parent / "data"


def _read(name):
    p = DATA / name
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def _month_end(ym):
    y, m = int(ym[:4]), int(ym[5:7])
    return date(y + (m == 12), m % 12 + 1, 1)


def check(today=None):
    """[(source, derniere donnee, age en jours, seuil)] pour les sources en retard."""
    today = today or date.today()
    desk, dtfe, bam = _read("desk_cache.json"), _read("dtfe_cache.json"), bam_series.load()

    def last(d):
        k = [x for x, v in (d or {}).items() if v]
        return max(k) if k else None
    infl = last(bam.get("inflation"))
    decisions = bam_series.decisions()
    meetings = bam.get("meetings") or []
    items = [
        ("Courbe BAM", last(desk.get("curve")), 6),
        ("Adjudications BAM", last(desk.get("auction")), 18),
        ("MONIA", last(bam.get("monia")), 6),
        ("Cotations E-Bond (DTFE)", last(dtfe.get("ebond")), 7),
        ("Taux directeur (site BAM)", last(bam.get("policy")), 7),
        ("Inflation (BAM)", _month_end(infl).isoformat() if infl else None, 62),
    ]
    late = []
    for name, d, limit in items:
        age = (today - date.fromisoformat(d)).days if d else None
        if age is None or age > limit:
            late.append((name, d, age, limit))
    # une reunion du Conseil passee depuis une semaine sans decision enregistree
    for m in meetings:
        age = (today - date.fromisoformat(m)).days
        if 7 <= age <= 120 and not any(abs((date.fromisoformat(d) - date.fromisoformat(m)).days) <= 4 for d, _ in decisions):
            late.append((f"Decision du Conseil du {m}", decisions[-1][0], age, 7))
    return late


if __name__ == "__main__":
    late = check()
    for name, d, age, limit in late:
        print(f"EN RETARD : {name} (derniere donnee {d or 'aucune'}, {age} j, seuil {limit} j)")
    if not late:
        print("Donnees a jour.")
    sys.exit(1 if late else 0)
