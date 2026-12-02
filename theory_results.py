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


def _chart_v3(path, lang):
    """Inline SVG: actual interbank rate vs the 2018 rule (one step ahead and dynamic), 2017-2026, in %."""
    W, H, L, R, T, B = 760, 250, 40, 12, 14, 30
    n = len(path)
    xs = [L + i * (W - L - R) / (n - 1) for i in range(n)]
    lo, hi = -1.0, 9.0
    Y = lambda v: T + (hi - max(lo, min(hi, v * 100))) / (hi - lo) * (H - T - B)
    grid = ""
    for v in range(0, 10, 2):
        gy = Y(v / 100)
        grid += (f'<line x1="{L}" x2="{W - R}" y1="{gy:.1f}" y2="{gy:.1f}" stroke="currentColor" stroke-opacity=".15"/>'
                 f'<text x="{L - 6}" y="{gy + 4:.1f}" text-anchor="end" font-size="11" fill="currentColor" fill-opacity=".6">{v}%</text>')
    years = "".join(f'<text x="{x:.1f}" y="{H - 10}" text-anchor="middle" font-size="11" fill="currentColor" fill-opacity=".6">{p["q"][:4]}</text>'
                    for x, p in zip(xs, path) if p["q"].endswith("Q1") and int(p["q"][:4]) % 2 == 1)
    line = lambda k: " ".join(f"{x:.1f},{Y(p[k]):.1f}" for x, p in zip(xs, path))
    lab = {"fr": ("Taux interbancaire observé", "Règle 2018, un trimestre à l'avance", "Règle 2018 livrée à elle-même (plafonnée à 9 % sur le graphique)"),
           "en": ("Actual interbank rate", "2018 rule, one quarter ahead", "2018 rule left to itself (capped at 9% on the chart)")}[lang]
    legend = (f'<div style="display:flex;gap:18px;flex-wrap:wrap;font-size:12.5px;opacity:.8;margin:6px 4px 0">'
              f'<span><span style="display:inline-block;width:18px;height:3px;background:currentColor;vertical-align:middle"></span> {lab[0]}</span>'
              f'<span><span style="display:inline-block;width:18px;height:3px;background:#0092EF;vertical-align:middle"></span> {lab[1]}</span>'
              f'<span><span style="display:inline-block;width:18px;border-top:2px dashed #E5484D;vertical-align:middle"></span> {lab[2]}</span></div>')
    return (f'<div class="pr-curve"><svg viewBox="0 0 {W} {H}" role="img" aria-label="{lab[0]}">{grid}{years}'
            f'<polyline points="{line("dynamic")}" fill="none" stroke="#E5484D" stroke-dasharray="5 4" stroke-width="1.8"/>'
            f'<polyline points="{line("one_step")}" fill="none" stroke="#0092EF" stroke-width="2.2"/>'
            f'<polyline points="{line("actual")}" fill="none" stroke="currentColor" stroke-width="2.4"/></svg>{legend}</div>')


def _v3(lang):
    r = json.loads((RES.parent / "results_v3.json").read_text(encoding="utf-8"))
    s, a, b = r["primary"]["scores"], r["R1_naive"]["scores"], r["R2_expanding"]["scores"]
    path = r["primary"]["path"]
    c = [sum(abs(p["c_" + k]) for p in path) / len(path) * 100 for k in ("inflation", "output", "reserves")]
    tmin, tmax = min(p["target"] for p in path) * 100, max(p["target"] for p in path) * 100
    hits = sum(1 for m in r["moves"] if m["same_sign"])
    f1 = lambda x: _f(x, lang, 1)
    if lang == "fr":
        rows = [["<b>Règle 2018</b>, un trimestre à l'avance", f1(s["rmse_rule_bp"]) + " pb", f"{s['direction_hits']} / {s['direction_n']}"],
                ["Taux inchangé (marche aléatoire)", f1(s["rmse_rw_bp"]) + " pb", "&ndash;"],
                ["Règle 2018 livrée à elle-même depuis fin 2016", f1(s["rmse_dynamic_bp"]) + " pb", "&ndash;"],
                ["Taux figé à son niveau de fin 2016", f1(s["rmse_flat_bp"]) + " pb", "&ndash;"]]
        return ("<h4>13.6 Variante v3 : la règle de taux estimée par BAM en 2018 (échec)</h4>"
                "<p>Idée : au lieu d'inventer une règle, reprendre celle que le département de la recherche de BAM a estimée dans un modèle néo-keynésien "
                "(El Othmani, 2018, document de travail, données trimestrielles 1998-2016), et regarder si elle décrit ce que BAM a fait <b>après</b> : 2017-2026. "
                "Le taux interbancaire y suit son niveau passé à 84 %, et pour les 16 % restants une cible qui monte avec l'inflation attendue (coefficient 1,82) et l'activité (0,57), "
                "et baisse quand les réserves de change sont au-dessus de leur tendance (0,72). Protocole figé avant le calcul (<code>model/SPEC_v3.md</code>). "
                "Ce n'est pas le modèle officiel de BAM (MQPM), dont les coefficients ne sont pas publics.</p>"
                + tbl(["Prévision du taux interbancaire, 2017-2026", "Erreur moyenne (RMSE)", "Bon sens quand le taux a bougé d'au moins 10 pb"], rows)
                + _chart_v3(path, "fr")
                + f"<p><b>Verdict : la règle ne décrit pas 2017-2026.</b> Prévoir « le taux ne bouge pas » se trompe de {f1(s['rmse_rw_bp'])} pb en moyenne, la règle de {f1(s['rmse_rule_bp'])} pb. "
                  f"Elle trouve le bon sens dans {s['direction_hits']} trimestres de mouvement sur {s['direction_n']} (intervalle à 95 % : {_pct(s['direction_ci95'][0], 'fr')} à {_pct(s['direction_ci95'][1], 'fr')}) : "
                  f"juste pour les baisses de 2020 et les hausses de 2022-2023, faux pour les baisses de 2024-2025. Les variantes prévues (attentes naïves, taux neutre recalculé au fil de l'eau) donnent {f1(a['rmse_rule_bp'])} et {f1(b['rmse_rule_bp'])} pb : même verdict.</p>"
                  "<p>Pourquoi, d'après un diagnostic fait après coup :</p><ul>"
                  f"<li><b>La règle réagit beaucoup trop fort.</b> Sa cible varie de {f1(tmin)} % à {f1(tmax)} % sur la période, quand le taux observé est resté entre 1,5 et 3 %. "
                  f"En moyenne, l'inflation y pèse {f1(c[0])} points, les réserves {f1(c[2])} et l'activité {f1(c[1])}. Le FMI faisait le même constat sur le modèle officiel : BAM a été « plus prudente que sa fonction de réaction » après 2008.</li>"
                  f"<li><b>Le taux neutre a baissé.</b> La règle ramène le taux vers sa moyenne de 1998-2016, 3,5 %, alors que BAM a gravité autour de 2,3 % : un biais de {f1(s['mean_bias_bp'])} pb par trimestre.</li>"
                  "<li><b>Un modèle estimé n'est pas une règle de décision.</b> Dans le modèle, les gros écarts sont absorbés par des chocs de politique monétaire ; hors échantillon, sans ces chocs, la règle seule surréagit.</li></ul>"
                  "<p>Ce que ça apprend : BAM bouge peu et tard, bien moins que ce qu'impliquent ses propres estimations. C'est ce que teste v4 (13.7) : réestimer la règle sur les prévisions d'inflation que BAM publie à chaque Conseil.</p>")
    rows = [["<b>2018 rule</b>, one quarter ahead", f1(s["rmse_rule_bp"]) + " bp", f"{s['direction_hits']} / {s['direction_n']}"],
            ["Rate unchanged (random walk)", f1(s["rmse_rw_bp"]) + " bp", "&ndash;"],
            ["2018 rule left to itself from end-2016", f1(s["rmse_dynamic_bp"]) + " bp", "&ndash;"],
            ["Rate frozen at its end-2016 level", f1(s["rmse_flat_bp"]) + " bp", "&ndash;"]]
    return ("<h4>13.6 Variant v3: the policy rule BAM estimated in 2018 (failed)</h4>"
            "<p>Idea: instead of inventing a rule, take the one BAM's research department estimated in a New Keynesian model "
            "(El Othmani, 2018, working paper, quarterly data 1998-2016), and check whether it describes what BAM did <b>afterwards</b>: 2017-2026. "
            "The interbank rate follows its past level at 84%, and for the remaining 16% a target that rises with expected inflation (coefficient 1.82) and activity (0.57), "
            "and falls when foreign reserves are above trend (0.72). Protocol frozen before running (<code>model/SPEC_v3.md</code>). "
            "This is not BAM's official model (MQPM), whose coefficients are not public.</p>"
            + tbl(["Interbank rate forecast, 2017-2026", "Average error (RMSE)", "Right direction when the rate moved by 10 bp or more"], rows)
            + _chart_v3(path, "en")
            + f"<p><b>Verdict: the rule does not describe 2017-2026.</b> Forecasting 'the rate does not move' is off by {f1(s['rmse_rw_bp'])} bp on average, the rule by {f1(s['rmse_rule_bp'])} bp. "
              f"It gets the direction right in {s['direction_hits']} of {s['direction_n']} moving quarters (95% interval: {_pct(s['direction_ci95'][0], 'en')} to {_pct(s['direction_ci95'][1], 'en')}): "
              f"right for the 2020 cuts and the 2022-2023 hikes, wrong for the 2024-2025 cuts. The planned variants (naive expectations, neutral rate updated over time) give {f1(a['rmse_rule_bp'])} and {f1(b['rmse_rule_bp'])} bp: same verdict.</p>"
              "<p>Why, from a diagnosis made afterwards:</p><ul>"
              f"<li><b>The rule reacts far too strongly.</b> Its target ranges from {f1(tmin)}% to {f1(tmax)}% over the period, while the actual rate stayed between 1.5 and 3%. "
              f"On average inflation weighs {f1(c[0])} points in it, reserves {f1(c[2])} and activity {f1(c[1])}. The IMF made the same point about the official model: BAM was 'more conservative than anticipated in her reaction function' after 2008.</li>"
              f"<li><b>The neutral rate fell.</b> The rule pulls the rate towards its 1998-2016 average, 3.5%, while BAM stayed around 2.3%: a bias of {f1(s['mean_bias_bp'])} bp per quarter.</li>"
              "<li><b>An estimated model is not a decision rule.</b> In the model, large gaps are absorbed by monetary policy shocks; out of sample, without those shocks, the rule alone overreacts.</li></ul>"
              "<p>What it teaches: BAM moves little and late, far less than its own estimates imply. That is what v4 tests (13.7): re-estimating the rule on the inflation forecasts BAM publishes at each Council meeting.</p>")


def _v4(lang):
    r = json.loads((RES.parent / "results_v4.json").read_text(encoding="utf-8"))
    s, a, full = r["primary"]["scores"], r["R1_next_year"]["scores"], r["primary"]["full_sample"]
    f1 = lambda x: _f(x, lang, 1)
    f2 = lambda x: _f(x, lang, 2)
    if lang == "fr":
        rows = [["<b>Règle réestimée (v4)</b>", f1(s["rmse_rule_bp"]) + " pb", f"{s['moves_caught']} / {s['moves']}", f"{s['false_alarms']} / {s['holds']}"],
                ["Taux inchangé", f1(s["rmse_rw_bp"]) + " pb", f"0 / {s['moves']}", f"0 / {s['holds']}"]]
        return ("<h4>13.7 Variante v4 : la règle réestimée sur les prévisions de BAM (échec, mais instructif)</h4>"
                "<p>Idée : puisque la règle de 2018 réagissait trop fort, réestimer la règle sur les décisions réelles de BAM, avec la <b>prévision d'inflation que BAM publie à chaque Conseil</b>. "
                "Ces prévisions ont été relevées à la main dans 44 communiqués (septembre 2014 à septembre 2026). Règle : taux décidé = constante + ρ &times; taux précédent + b &times; prévision d'inflation à quatre trimestres, "
                "estimée par moindres carrés, testée réunion par réunion en n'apprenant que sur le passé. Protocole figé avant le calcul (<code>model/SPEC_v4.md</code>), en reconnaissant qu'il a été conçu après l'échec de v3.</p>"
                + tbl(["Prévision du taux décidé, juin 2019 à septembre 2026", "Erreur moyenne (RMSE)", "Mouvements annoncés dans le bon sens", "Fausses alertes"], rows)
                + f"<p><b>Verdict : échec selon le critère fixé.</b> L'erreur est un peu plus faible que « le taux ne bouge pas » ({f1(s['rmse_rule_bp'])} contre {f1(s['rmse_rw_bp'])} pb), "
                  f"mais la règle n'annonce qu'un mouvement sur {s['moves']} (la hausse de mars 2023). Avec la seule prévision de l'année suivante, {f1(a['rmse_rule_bp'])} pb et {a['moves_caught']} mouvements sur {a['moves']} : même verdict.</p>"
                  "<p>Ce qui est instructif, ce sont les coefficients estimés sur toute la période :</p><ul>"
                  f"<li><b>Inertie</b> : {f2(full['rho'])}. BAM garde à chaque Conseil environ {round(full['rho'] * 100)} % de son taux précédent, comme dans le modèle de 2018 (0,84).</li>"
                  f"<li><b>Réaction de long terme à l'inflation prévue</b> : {f2(full['long_run_response'])}, contre 1,82 dans le modèle de 2018. Quand BAM prévoit un point d'inflation de plus, son taux finit par monter d'environ {f2(full['long_run_response'])} point. "
                  "C'est moins d'un pour un : le taux réel baisse quand l'inflation prévue monte. Une banque centrale qui ne vise que l'inflation réagirait plus fort.</li>"
                  "<li><b>Lecture</b> : BAM bouge rarement, par petits pas, et réagit bien moins que ce que la théorie (et ses propres estimations de 2018) suggère. Les mouvements dépendent d'autres facteurs que la prévision d'inflation : activité, chocs de 2020, prudence face à l'incertitude.</li></ul>"
                  "<p>Prévisions relevées à la main dans les communiqués : <code>model/bam_inflation_forecasts.csv</code> (six réunions sans communiqué archivé sont exclues ; quelques valeurs viennent de formulations comme « autour de 1 % » et sont signalées).</p>")
    rows = [["<b>Re-estimated rule (v4)</b>", f1(s["rmse_rule_bp"]) + " bp", f"{s['moves_caught']} / {s['moves']}", f"{s['false_alarms']} / {s['holds']}"],
            ["Unchanged rate", f1(s["rmse_rw_bp"]) + " bp", f"0 / {s['moves']}", f"0 / {s['holds']}"]]
    return ("<h4>13.7 Variant v4: the rule re-estimated on BAM's forecasts (failed, but instructive)</h4>"
            "<p>Idea: since the 2018 rule reacted too strongly, re-estimate the rule on BAM's actual decisions, using the <b>inflation forecast BAM publishes at each Council meeting</b>. "
            "These forecasts were read by hand from 44 press releases (September 2014 to September 2026). Rule: rate decided = constant + ρ &times; previous rate + b &times; four-quarter inflation forecast, "
            "estimated by least squares and tested meeting by meeting, learning only from the past. Protocol frozen before running (<code>model/SPEC_v4.md</code>), acknowledging it was designed after v3 failed.</p>"
            + tbl(["Forecast of the rate decided, June 2019 to September 2026", "Average error (RMSE)", "Moves called in the right direction", "False alarms"], rows)
            + f"<p><b>Verdict: fails the criterion set in advance.</b> The error is slightly lower than 'the rate does not move' ({f1(s['rmse_rule_bp'])} vs {f1(s['rmse_rw_bp'])} bp), "
              f"but the rule calls only one of {s['moves']} moves (the March 2023 hike). Using only next year's forecast: {f1(a['rmse_rule_bp'])} bp and {a['moves_caught']} of {a['moves']} moves: same verdict.</p>"
              "<p>What is instructive is the set of coefficients estimated on the whole period:</p><ul>"
              f"<li><b>Inertia</b>: {f2(full['rho'])}. At each meeting BAM keeps about {round(full['rho'] * 100)}% of its previous rate, as in the 2018 model (0.84).</li>"
              f"<li><b>Long-run response to forecast inflation</b>: {f2(full['long_run_response'])}, against 1.82 in the 2018 model. When BAM forecasts one more point of inflation, its rate eventually rises by about {f2(full['long_run_response'])} point. "
              "That is less than one for one: the real rate falls when forecast inflation rises. A central bank targeting inflation alone would react more strongly.</li>"
              "<li><b>Reading</b>: BAM moves rarely, in small steps, and reacts far less than theory (and its own 2018 estimates) suggests. Its moves depend on more than the inflation forecast: activity, the 2020 shocks, caution under uncertainty.</li></ul>"
              "<p>Forecasts read by hand from the press releases: <code>model/bam_inflation_forecasts.csv</code> (six meetings without an archived press release are left out; a few values come from wording such as 'around 1%' and are flagged).</p>")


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
              f"Chaque nouvelle variante sera inscrite dans <code>model/VARIANTS.md</code> ({n_var} variantes testées à ce jour, voir 13.5 à 13.7).</p>"
            + "<h4>13.5 Variante v2 : l'écart du taux réel (échec)</h4>"
              "<p>Idée (logique de la règle de Taylor, section 2) : BAM bouge quand le <b>taux réel</b> (taux directeur moins inflation) s'éloigne trop de son niveau <b>neutre</b>, "
              "estimé à chaque réunion comme la moyenne du taux réel passé. Spécification figée avant le calcul (<code>model/SPEC_v2.md</code>), en reconnaissant qu'elle a été conçue après avoir vu les erreurs de v1.</p>"
              f"<p>Résultat : Brier {_f(v2b, 'fr')}, <b>moins bon que v1</b> ({_f(m['brier'], 'fr')}), et le hasard fait aussi bien dans {_pct(v2p, 'fr')} des tirages. <b>v2 est rejetée, v1 reste la référence.</b> "
              f"Deux leçons. (1) Avant septembre 2022, le modèle n'avait jamais vu un taux réel aussi éloigné du neutre ; il a extrapolé à l'envers et donné {_pct(sep22['p_model'], 'fr')} à la hausse de septembre 2022. "
              "(2) Les baisses de 2014, 2016 et 2020 ont eu lieu avec un taux réel à moins d'un point du neutre, comme beaucoup de maintiens : ce chiffre seul ne les distingue pas.</p>"
              "<p>Pistes écartées faute de données : l'enquête d'anticipations d'inflation n'apparaît dans les communiqués qu'à partir de septembre 2022, et le PIB trimestriel ne commence qu'en 2014.</p>"
            + _v3("fr")
            + _v4("fr")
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
          f"Every new variant will be logged in <code>model/VARIANTS.md</code> ({n_var} variants tested so far, see 13.5 to 13.7).</p>"
        + "<h4>13.5 Variant v2: the real-rate gap (failed)</h4>"
          "<p>Idea (Taylor-rule logic, section 2): BAM moves when the <b>real rate</b> (key rate minus inflation) drifts too far from its <b>neutral</b> level, "
          "estimated at each meeting as the average past real rate. Specification frozen before running (<code>model/SPEC_v2.md</code>), acknowledging it was designed after seeing v1's errors.</p>"
          f"<p>Result: Brier {_f(v2b, 'en')}, <b>worse than v1</b> ({_f(m['brier'], 'en')}), and chance does as well in {_pct(v2p, 'en')} of shuffles. <b>v2 is rejected; v1 remains the benchmark.</b> "
          f"Two lessons. (1) Before September 2022 the model had never seen a real rate that far from neutral; it extrapolated the wrong way and gave the September 2022 hike {_pct(sep22['p_model'], 'en')}. "
          "(2) The cuts of 2014, 2016 and 2020 happened with the real rate less than one point from neutral, like many holds: this number alone cannot tell them apart.</p>"
          "<p>Leads dropped for lack of data: the inflation-expectations survey only appears in the press releases from September 2022, and quarterly GDP only starts in 2014.</p>"
        + _v3("en")
        + _v4("en")
    ))
