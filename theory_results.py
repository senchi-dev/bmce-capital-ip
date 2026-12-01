"""Section 'First result: baseline v1' (FR + EN), generated from model/results_v1.json so the numbers never drift."""
import json
from pathlib import Path

from theory_common import call, tbl

RES = Path(__file__).parent / "model" / "results_v1.json"


def _f(x, lang, d=3):
    s = f"{x:.{d}f}"
    return s.replace(".", ",") if lang == "fr" else s


def _pct(x, lang):
    return f"{round(x * 100)} %" if lang == "fr" else f"{round(x * 100)}%"


def _chart(preds, lang):
    """Inline SVG: model probability at each test meeting, actual moves marked."""
    W, H, L, R, T, B = 760, 230, 40, 12, 14, 30
    n = len(preds)
    xs = [L + i * (W - L - R) / (n - 1) for i in range(n)]
    ys = [T + (1 - p["p_model"]) * (H - T - B) for p in preds]
    coin = [T + (1 - p["p_coin"]) * (H - T - B) for p in preds]
    line = " ".join(f"{x:.1f},{y:.1f}" for x, y in zip(xs, ys))
    cline = " ".join(f"{x:.1f},{y:.1f}" for x, y in zip(xs, coin))
    grid = ""
    for v in (0, 0.5, 1):
        gy = T + (1 - v) * (H - T - B)
        grid += (f'<line x1="{L}" x2="{W - R}" y1="{gy:.1f}" y2="{gy:.1f}" stroke="currentColor" stroke-opacity=".15"/>'
                 f'<text x="{L - 6}" y="{gy + 4:.1f}" text-anchor="end" font-size="11" fill="currentColor" fill-opacity=".6">{int(v * 100)}%</text>')
    years, last = "", None
    for x, p in zip(xs, preds):
        yr = p["date"][:4]
        if yr != last and int(yr) % 2 == 1:
            years += f'<text x="{x:.1f}" y="{H - 10}" text-anchor="middle" font-size="11" fill="currentColor" fill-opacity=".6">{yr}</text>'
        last = yr
    dots = ""
    for x, y, p in zip(xs, ys, preds):
        if p["y"] == 1:
            col = "#E5484D" if p["change"] < 0 else "#14A38B"
            dots += f'<circle cx="{x:.1f}" cy="{y:.1f}" r="5" fill="{col}"><title>{p["date"]}: {p["change"]:+.2f} pt, p = {p["p_model"]:.2f}</title></circle>'
    lab = {"fr": ("Probabilité de mouvement donnée par le modèle", "pièce au taux de base", "baisse", "hausse"),
           "en": ("Model probability of a move", "base-rate coin", "cut", "hike")}[lang]
    legend = (f'<div style="display:flex;gap:18px;flex-wrap:wrap;font-size:12.5px;opacity:.8;margin:6px 4px 0">'
              f'<span><span style="display:inline-block;width:18px;height:3px;background:#0092EF;vertical-align:middle"></span> {lab[0]}</span>'
              f'<span><span style="display:inline-block;width:18px;border-top:2px dashed currentColor;vertical-align:middle;opacity:.6"></span> {lab[1]}</span>'
              f'<span style="color:#E5484D">&#9679; {lab[2]}</span><span style="color:#14A38B">&#9679; {lab[3]}</span></div>')
    return (f'<div class="pr-curve"><svg viewBox="0 0 {W} {H}" role="img" aria-label="{lab[0]}">{grid}{years}'
            f'<polyline points="{cline}" fill="none" stroke="currentColor" stroke-opacity=".45" stroke-dasharray="4 4" stroke-width="1.5"/>'
            f'<polyline points="{line}" fill="none" stroke="#0092EF" stroke-width="2.2"/>{dots}</svg>{legend}</div>')


def results_section(lang):
    r = json.loads(RES.read_text(encoding="utf-8"))
    s, te, pm, dr = r["scores"], r["test"], r["permutation"], r["direction_rule"]
    preds = r["predictions"]
    r2 = json.loads((RES.parent / "results_v2.json").read_text(encoding="utf-8"))
    n_var = sum(1 for _ in RES.parent.glob("results_v*.json"))
    v2b, v2p = r2["scores"]["p_model"]["brier"], r2["permutation"]["p_value"]
    sep22 = next(p for p in r2["predictions"] if p["date"].startswith("2022-09"))

    def sub(rows):
        return sum((p["p_model"] - p["y"]) ** 2 for p in rows) / len(rows), sum((p["p_coin"] - p["y"]) ** 2 for p in rows) / len(rows)

    ex = [p for p in preds if not ("2022-01-01" <= p["date"] <= "2023-12-31")]
    ex_m, ex_c = sub(ex)
    m = s["p_model"]
    names = {"fr": {"p_model": "<b>Modèle v1</b>", "p_hold": "Toujours maintien", "p_repeat": "Répéter la dernière décision", "p_coin": "Pièce au taux de base"},
             "en": {"p_model": "<b>Model v1</b>", "p_hold": "Always hold", "p_repeat": "Repeat last decision", "p_coin": "Base-rate coin"}}[lang]
    rows = [[names[k], _f(s[k]["brier"], lang), _f(s[k]["logloss"], lang), f'{s[k]["moves_caught"]} / {s[k]["moves"]}', str(s[k]["false_alarms"])]
            for k in ["p_model", "p_coin", "p_hold", "p_repeat"]]

    if lang == "fr":
        head = ["Prévision", "Brier (plus bas = mieux)", "Log-loss", "Mouvements détectés (seuil 50 %)", "Fausses alertes"]
        return ("results", "13. Premier résultat : modèle de base v1", (
            call("key", "En une phrase",
                 f"Le modèle v1 bat formellement les trois références (Brier {_f(m['brier'], 'fr')} contre {_f(s['p_coin']['brier'], 'fr')} pour la meilleure), "
                 f"et le hasard ne fait aussi bien que dans {_pct(pm['p_value'], 'fr')} des tirages. <b>Mais ce gain vient presque entièrement de 2022-2023</b> : hors de cet épisode, il fait légèrement moins bien qu'une pièce.")
            + "<h4>13.1 Ce qui a été fixé avant de regarder</h4>"
              "<p>La spécification complète a été écrite et publiée (fichier <code>model/SPEC_v1.md</code> du dépôt) <b>avant</b> le premier calcul. "
              "Cible : <b>mouvement (1) ou maintien (0)</b> à chaque Conseil. Une seule variable, parce que "
              f"{r['sample']['moves']} mouvements n'en supportent qu'une (section 9) : <b>l'écart absolu entre l'inflation et 2 %</b>, |inflation &minus; 2|. "
              "L'inflation utilisée est celle du mois M&minus;2 pour un Conseil tenu le mois M, car elle était forcément publiée avant la réunion. "
              "Estimation par la régression logistique de Firth. Test walk-forward en fenêtre croissante : on n'apprend que sur les réunions passées, on prédit la suivante, on avance d'une réunion.</p>"
              f"<p>Échantillon : {r['sample']['meetings']} réunions depuis 2008. Test : {te['meetings']} réunions de mars 2013 à septembre 2026, dont {te['moves']} mouvements. "
              "Inflation : indice des prix à la consommation du Maroc (HCP), série mensuelle republiée par le FMI depuis 2007 ; écart moyen de 0,05 point avec l'inflation publiée par BAM sur 2018-2026.</p>"
            + "<h4>13.2 Scores sur la période de test</h4>"
            + tbl(head, rows)
            + _chart(preds, "fr")
            + "<h4>13.3 Comment lire ces chiffres</h4>"
              "<ul>"
              f"<li><b>Le score de Brier</b> mesure l'erreur moyenne des probabilités. « Toujours maintien » se trompe à chaque mouvement avec une certitude totale ; la pièce dit toujours la même petite probabilité ; v1 fait mieux que les deux.</li>"
              f"<li><b>Test de permutation</b> : en mélangeant {str(pm['n'])[:-3] + ' ' + str(pm['n'])[-3:]} fois les résultats réels, le hasard atteint un Brier aussi bon dans {_pct(pm['p_value'], 'fr')} des cas (p = {_f(pm['p_value'], 'fr', 3)}).</li>"
              f"<li><b>Au seuil de 50 %, v1 ne détecte que {m['moves_caught']} mouvements sur {m['moves']}</b> (intervalle à 95 % : {_pct(m['recall_ci95'][0], 'fr')} à {_pct(m['recall_ci95'][1], 'fr')}). "
              "Ce sont les hausses de fin 2022 et mars 2023. Les baisses de 2014, 2016, 2020 et 2024-2025 ont eu lieu avec une inflation entre 0 et 2 % : un écart à 2 % trop faible pour que la variable donne l'alerte.</li>"
              f"<li><b>Hors 2022-2023</b>, Brier du modèle {_f(ex_m, 'fr')} contre {_f(ex_c, 'fr')} pour la pièce : pas de gain. C'est exactement le piège « un seul épisode chanceux » décrit en section 11.3.</li>"
              f"<li><b>Direction</b> : la règle « même sens que le mouvement précédent » a raison pour {dr['hits']} mouvements sur {dr['moves']} de la période de test.</li>"
              "</ul>"
            + "<h4>13.4 Verdict et suite</h4>"
              "<p>Selon le critère fixé à l'avance, v1 <b>passe</b>. Honnêtement, il apprend surtout une chose : « quand l'inflation explose, BAM bouge ». "
              "Il ne voit pas les baisses, qui sont la majorité des mouvements. v1 devient la barre à battre. La piste suivante doit expliquer les baisses : "
              "l'activité (croissance, output gap) et les anticipations d'inflation de l'enquête trimestrielle de BAM, extraites des communiqués. "
              f"Chaque nouvelle variante sera inscrite dans <code>model/VARIANTS.md</code> ({n_var} variantes testées à ce jour, voir 13.5).</p>"
            + "<h4>13.5 Variante v2 : l'écart du taux réel (échec)</h4>"
              "<p>Idée (logique de la règle de Taylor, section 2) : BAM bouge quand le <b>taux réel</b> (taux directeur moins inflation) s'éloigne trop de son niveau <b>neutre</b>, "
              "estimé à chaque réunion comme la moyenne du taux réel passé. Spécification figée avant le calcul (<code>model/SPEC_v2.md</code>), en reconnaissant qu'elle a été conçue après avoir vu les erreurs de v1.</p>"
              f"<p>Résultat : Brier {_f(v2b, 'fr')}, <b>moins bon que v1</b> ({_f(m['brier'], 'fr')}), et le hasard fait aussi bien dans {_pct(v2p, 'fr')} des tirages. <b>v2 est rejetée, v1 reste la référence.</b> "
              f"Deux leçons. (1) Avant septembre 2022, le modèle n'avait jamais vu un taux réel aussi éloigné du neutre ; il a extrapolé à l'envers et donné {_pct(sep22['p_model'], 'fr')} à la hausse de septembre 2022. "
              "(2) Les baisses de 2014, 2016 et 2020 ont eu lieu avec un taux réel à moins d'un point du neutre, comme beaucoup de maintiens : ce chiffre seul ne les distingue pas.</p>"
              "<p>Pistes écartées faute de données : l'enquête d'anticipations d'inflation n'apparaît dans les communiqués qu'à partir de septembre 2022, et le PIB trimestriel ne commence qu'en 2014.</p>"
        ))

    head = ["Forecast", "Brier (lower = better)", "Log-loss", "Moves caught (50% threshold)", "False alarms"]
    return ("results", "13. First result: baseline v1", (
        call("key", "In one sentence",
             f"Model v1 formally beats all three benchmarks (Brier {_f(m['brier'], 'en')} against {_f(s['p_coin']['brier'], 'en')} for the best one), "
             f"and chance matches it in only {_pct(pm['p_value'], 'en')} of shuffles. <b>But nearly all of the gain comes from 2022-2023</b>: outside that episode it does slightly worse than a coin.")
        + "<h4>13.1 What was fixed before looking</h4>"
          "<p>The full specification was written and published (file <code>model/SPEC_v1.md</code> in the repository) <b>before</b> the first calculation. "
          "Target: <b>move (1) or hold (0)</b> at each Council meeting. One input, because "
          f"{r['sample']['moves']} moves support only one (section 9): <b>the distance of inflation from 2%</b>, |inflation &minus; 2|. "
          "The inflation figure used is the one for month M&minus;2 for a meeting held in month M, because it was always published before the meeting. "
          "Estimated with Firth's logistic regression. Expanding-window walk-forward test: learn only from past meetings, predict the next one, move forward one meeting.</p>"
          f"<p>Sample: {r['sample']['meetings']} meetings since 2008. Test: {te['meetings']} meetings from March 2013 to September 2026, including {te['moves']} moves. "
          "Inflation: Morocco's consumer price index (HCP), monthly series republished by the IMF since 2007; mean gap of 0.05 points against BAM's published inflation over 2018-2026.</p>"
        + "<h4>13.2 Scores over the test period</h4>"
        + tbl(head, rows)
        + _chart(preds, "en")
        + "<h4>13.3 How to read these numbers</h4>"
          "<ul>"
          "<li><b>The Brier score</b> measures the average error of the probabilities. 'Always hold' is wrong with full certainty at every move; the coin always says the same small probability; v1 beats both.</li>"
          f"<li><b>Permutation test</b>: shuffling the real outcomes {pm['n']:,} times, chance reaches as good a Brier in {_pct(pm['p_value'], 'en')} of cases (p = {_f(pm['p_value'], 'en', 3)}).</li>"
          f"<li><b>At a 50% threshold, v1 catches only {m['moves_caught']} of {m['moves']} moves</b> (95% interval: {_pct(m['recall_ci95'][0], 'en')} to {_pct(m['recall_ci95'][1], 'en')}). "
          "They are the hikes of late 2022 and March 2023. The cuts of 2014, 2016, 2020 and 2024-2025 happened with inflation between 0 and 2%: too small a distance from 2% for the input to raise the alarm.</li>"
          f"<li><b>Outside 2022-2023</b>, the model's Brier is {_f(ex_m, 'en')} against {_f(ex_c, 'en')} for the coin: no gain. That is exactly the 'one lucky episode' trap from section 11.3.</li>"
          f"<li><b>Direction</b>: the rule 'same direction as the previous move' is right for {dr['hits']} of the {dr['moves']} test-period moves.</li>"
          "</ul>"
        + "<h4>13.4 Verdict and next step</h4>"
          "<p>By the criterion fixed in advance, v1 <b>passes</b>. Honestly, it mostly learned one thing: 'when inflation explodes, BAM moves'. "
          "It cannot see the cuts, which are most of the moves. v1 is now the bar to beat. The next step has to explain the cuts: "
          "activity (growth, output gap) and the inflation expectations from BAM's quarterly survey, extracted from the press releases. "
          f"Every new variant will be logged in <code>model/VARIANTS.md</code> ({n_var} variants tested so far, see 13.5).</p>"
        + "<h4>13.5 Variant v2: the real-rate gap (failed)</h4>"
          "<p>Idea (Taylor-rule logic, section 2): BAM moves when the <b>real rate</b> (key rate minus inflation) drifts too far from its <b>neutral</b> level, "
          "estimated at each meeting as the average past real rate. Specification frozen before running (<code>model/SPEC_v2.md</code>), acknowledging it was designed after seeing v1's errors.</p>"
          f"<p>Result: Brier {_f(v2b, 'en')}, <b>worse than v1</b> ({_f(m['brier'], 'en')}), and chance does as well in {_pct(v2p, 'en')} of shuffles. <b>v2 is rejected; v1 remains the benchmark.</b> "
          f"Two lessons. (1) Before September 2022 the model had never seen a real rate that far from neutral; it extrapolated the wrong way and gave the September 2022 hike {_pct(sep22['p_model'], 'en')}. "
          "(2) The cuts of 2014, 2016 and 2020 happened with the real rate less than one point from neutral, like many holds: this number alone cannot tell them apart.</p>"
          "<p>Leads dropped for lack of data: the inflation-expectations survey only appears in the press releases from September 2022, and quarterly GDP only starts in 2014.</p>"
    ))
