/* ---------- Desk taux MAD : note du matin, courbe & rich/cheap, adjudications (donnees calculees par desk.py) ---------- */
const DKS = { tab:"note", settle:null };
const dkFr = ()=>LANG!=="en";
const DK_MINUS = String.fromCharCode(8722), DK_NB = String.fromCharCode(160);

const DK_MON=["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"];
function dkDate(iso){ if(!iso) return ""; if(dkFr()) return prDate(prParseISO(iso)); const [y,m,d]=iso.split("-").map(Number); return `${d} ${DK_MON[m-1]} ${y}`; }
function dkEch(s){ if(dkFr()) return s; const [d,m,y]=s.split("/").map(Number); return `${d} ${DK_MON[m-1]} ${y}`; }   // "JJ/MM/AAAA" BAM
function dkSign(x,d){ const h=0.5*Math.pow(10,-d); if(x>=h) return "+"+prNum(x,d); if(x<=-h) return DK_MINUS+prNum(-x,d); return prNum(0,d); }
function dkBp(x,d){ if(x==null||isNaN(x)) return "n.d."; return dkSign(x,d==null?1:d)+DK_NB+(dkFr()?"pb":"bp"); }
function dkPctNum(v,d){ return v==null?"n.d.":prNum(v,d==null?3:d)+DK_NB+"%"; }   // v deja en %
/* maturite residuelle lisible : "48 j", "8 mois", "5 ans 5 mois" (annees decimales = jours / 365) */
function dkRes(years){ const fr=dkFr(), d=Math.round(years*365);
  if(d<92) return d+DK_NB+(fr?"j":"d");
  const mo=Math.round(years*12), y=Math.floor(mo/12), m=mo%12;
  const ys=y?y+DK_NB+(fr?(y>1?"ans":"an"):(y>1?"yrs":"yr")):"", ms=m?m+DK_NB+(fr?"mois":(m>1?"mos":"mo")):"";
  return [ys,ms].filter(Boolean).join(" "); }
function dkCls(x){ return x==null?"":(x>0.05?"dk-up":(x<-0.05?"dk-dn":"")); }
/* variations de la note : ⟦+x⟧ vert (hausse), ⟦−x⟧ rouge (baisse) */
function dkMark(s){ return s.replace(/⟦([^⟧]*)⟧/g,(m,v)=>`<span class="${v[0]==="+"?"dk-up":(v[0]==="−"?"dk-dn":"")}">${v}</span>`); }
function dkPlain(s){ return s.replace(/[⟦⟧]/g,""); }
function dkTbl(head,rows,cls){ return `<div class="th-tbl ${cls||""}"><table><thead><tr>${head.map(h=>`<th>${h}</th>`).join("")}</tr></thead><tbody>${rows.join("")}</tbody></table></div>`; }
function dkTenorLabel(t){ return dkFr()?t.fr:t.en; }
function dkAucTenor(s){ if(dkFr()) return s; const m=/(\d+)\s*(semaines|ans|an)/.exec(s); return m?m[1]+(m[2]==="semaines"?"w":"y"):s; }

/* ---------- onglet 1 : note du matin ---------- */
function dkNoteTab(){
  const fr=dkFr(), D=DESK, C=D.comps;
  const secs=D.note[fr?"fr":"en"];
  const title=(fr?"Note du matin, desk taux MAD : ":"Morning note, MAD rates desk: ")+dkDate(D.built);
  const tRows=D.tenors.map(t=>`<tr><td><b>${dkTenorLabel(t)}</b></td><td>${prNum(t.days,0)}</td><td>${t.level==null?"n.d.":prPct(t.level)}</td>`
    +["d1d","d1w","d1m"].map(k=>`<td class="${dkCls(t[k])}">${dkBp(t[k])}</td>`).join("")+`</tr>`);
  const tHead=[fr?"Maturité":"Tenor", fr?"Jours":"Days", fr?"Taux":"Yield",
    (fr?"1 jour":"1 day")+`<br><span class="dk-sub">vs ${dkDate(C["1d"])}</span>`,
    (fr?"1 semaine":"1 week")+`<br><span class="dk-sub">vs ${dkDate(C["1w"])}</span>`,
    (fr?"1 mois":"1 month")+`<br><span class="dk-sub">vs ${dkDate(C["1m"])}</span>`];
  const pol=D.policy.rate;
  const mRows=D.monia.slice().reverse().map(m=>`<tr><td>${dkDate(m.date)}</td><td>${dkPctNum(m.monia)}</td><td>${dkBp((m.monia-pol)*100)}</td><td>${prNum(m.volume,0)}</td><td>${dkDate(m.published)}</td></tr>`);
  const gRows=D.global.map(g=>{
    const ch = g.kind==="rate" ? dkBp((g.value-g.prev)*100,0) : dkSign((g.value/g.prev-1)*100,2)+DK_NB+"%";
    const val = g.kind==="rate" ? dkPctNum(g.value,2) : prNum(g.value, g.kind==="fx"?4:2);
    return `<tr><td>${fr?g.fr:g.en}</td><td>${val}</td><td class="${dkCls(g.value-g.prev)}">${ch}</td><td>${dkDate(g.date)}</td><td>${dkDate(g.prev_date)}</td></tr>`; });
  return `
    <div class="dk-note">
      <div class="dk-note-hd"><div><div class="pr-lab">${fr?"Note du matin":"Morning note"}</div><div class="dk-note-t">${dkDate(D.built)}</div></div>
        <button type="button" class="btn dk-copy" id="dk-copy">${fr?"Copier la note":"Copy note"}</button></div>
      ${secs.map(x=>`<div class="dk-ns"><div class="dk-nh">${x.h}</div>${x.lead?`<p class="dk-nl">${x.lead}</p>`:""}<ul>${x.items.map(i=>`<li>${dkMark(i)}</li>`).join("")}</ul></div>`).join("")}
    </div>
    <section class="pr-sec"><h3>${fr?"Niveaux par maturité":"Levels by tenor"}</h3>
      <p class="dk-p">${fr?`Courbe de référence BAM du ${dkDate(D.asof)}, interpolée aux maturités standard avec les règles du pricer (annexe II.2.N). Taux monétaire jusqu'à 52 semaines, actuariel au-delà.`:`BAM reference curve of ${dkDate(D.asof)}, interpolated at standard tenors with the pricer's rules (annex II.2.N). Money-market rate up to 52 weeks, actuarial beyond.`}</p>
      ${dkTbl(tHead,tRows,"dk-num")}</section>
    <section class="pr-sec"><h3>${fr?"Marché monétaire : MONIA":"Money market: MONIA"}</h3>
      <p class="dk-p">${fr?`Écart au taux directeur de ${dkPctNum(pol,2)} (taux affiché par Bank Al-Maghrib). Volume au jour le jour en MDH.`:`Spread to the ${dkPctNum(pol,2)} policy rate (rate shown by Bank Al-Maghrib). Overnight volume in MAD millions.`}</p>
      ${dkTbl([fr?"Date de référence":"Reference date","MONIA",fr?"vs taux directeur":"vs policy rate",fr?"Volume (MDH)":"Volume (MADm)",fr?"Publié le":"Published"],mRows,"dk-num")}</section>
    ${D.global.length?`<section class="pr-sec"><h3>International</h3>
      <p class="dk-p">${fr?"Dernière observation disponible sur FRED et variation vs l'observation précédente (chaque série a sa propre date).":"Latest observation available on FRED and change vs the previous one (each series has its own date)."}</p>
      ${dkTbl([fr?"Série":"Series",fr?"Niveau":"Level",fr?"Variation":"Change","Date",fr?"Précédente":"Previous"],gRows,"dk-num")}</section>`:""}
    <section class="pr-sec"><h3>${fr?"Sources et règles":"Sources and rules"}</h3><ul>${(fr?[
      "Courbe : taux de référence des bons du Trésor publiés par Bank Al-Maghrib (marché secondaire), un tableau par jour ouvré.",
      "Variations en points de base calculées sur des taux arrondis à 3 décimales, comme publiés : une variation de 0,1 pb peut venir de l'arrondi de l'interpolation.",
      "Direction de la courbe : « quasi inchangée » si aucune maturité ne bouge d'au moins 1 pb, « légère » hausse ou baisse sous 3 pb, « contrastés » si des maturités bougent en sens opposés de plus de 0,5 pb.",
      "MONIA : page Indice MONIA de BAM (10 dernières séances publiées). Taux directeur : série quotidienne affichée sur le site de BAM. Date du prochain Conseil : annonce de BAM sur son site (calendrier 2026 arrêté le 16/12/2025).",
      "International : FRED (Federal Reserve Bank of St. Louis), séries DGS2, DGS10, ECBDFR, DEXUSEU, DCOILBRENTEU.",
      "Note générée automatiquement à partir des données, sans saisie manuelle. Pas une publication officielle de BMCE Capital."
    ]:[
      "Curve: Treasury bond reference rates published by Bank Al-Maghrib (secondary market), one table per business day.",
      "Changes in basis points are computed on rates rounded to 3 decimals, as published: a 0.1 bp change can come from interpolation rounding.",
      "Curve direction: \"broadly unchanged\" if no tenor moves by 1 bp or more, \"slightly\" higher or lower under 3 bp, \"mixed\" if tenors move in opposite directions by more than 0.5 bp.",
      "MONIA: BAM's MONIA index page (last 10 published sessions). Policy rate: daily series shown on BAM's website. Next Council date: BAM's announcement on its website (2026 calendar set on 16/12/2025).",
      "International: FRED (Federal Reserve Bank of St. Louis), series DGS2, DGS10, ECBDFR, DEXUSEU, DCOILBRENTEU.",
      "Note generated automatically from the data, with no manual input. Not an official BMCE Capital publication."
    ]).map(x=>`<li>${x}</li>`).join("")}</ul></section>`;
}
function dkCopy(){
  const fr=dkFr(), txt=[(fr?"Note du matin, desk taux MAD, ":"Morning note, MAD rates desk, ")+dkDate(DESK.built), ...DESK.note[fr?"fr":"en"].map(x=>[x.h.toUpperCase(), ...(x.lead?[x.lead]:[]), ...x.items.map(i=>"- "+dkPlain(i))].join("\n"))].join("\n\n");
  const b=document.getElementById("dk-copy");
  const ok=()=>{ b.textContent=fr?"Copiée":"Copied"; setTimeout(()=>{ b.textContent=fr?"Copier la note":"Copy note"; },1600); };
  if(navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(txt).then(ok,()=>{});
}

/* ---------- onglet 2 : courbe & rich/cheap ---------- */
function dkCurveSvg(){
  const fr=dkFr(), C=DESK.chart, W=760, H=300, ml=46, mr=18, mt=16, mb=36;
  const ys=C.fit.concat(C.obs.map(o=>o[1])).concat(C.prev_fit||[]).concat((C.prev_obs||[]).map(o=>o[1]));
  const ymin=Math.floor(Math.min(...ys)*4)/4-0.1, ymax=Math.ceil(Math.max(...ys)*4)/4+0.1, xmax=C.grid[C.grid.length-1]*1.03;
  const X=x=>ml+x/xmax*(W-ml-mr), Y=v=>H-mb-(v-ymin)/(ymax-ymin)*(H-mt-mb);
  let g="";
  for(let v=Math.ceil(ymin*2)/2; v<=ymax; v+=0.5) g+=`<line x1="${ml}" x2="${W-mr}" y1="${Y(v)}" y2="${Y(v)}" stroke="var(--line)"/><text x="${ml-8}" y="${Y(v)+4}" text-anchor="end" font-size="11" fill="var(--muted)">${prNum(v,1)}</text>`;
  for(let x=0; x<=xmax; x+=5) g+=`<text x="${X(x)}" y="${H-12}" text-anchor="middle" font-size="11" fill="var(--muted)">${x}${fr?" a":"y"}</text>`;
  const path=(arr)=>C.grid.map((x,i)=>(i?"L":"M")+X(x).toFixed(1)+" "+Y(arr[i]).toFixed(1)).join(" ");
  if(C.prev_fit){ g+=`<path d="${path(C.prev_fit)}" fill="none" stroke="var(--muted)" stroke-width="1.6" stroke-dasharray="5 5"/>`;
    for(const o of C.prev_obs) g+=`<circle cx="${X(o[0])}" cy="${Y(o[1])}" r="3.5" fill="var(--panel)" stroke="var(--muted)" stroke-width="1.4"/>`; }
  g+=`<path d="${path(C.fit)}" fill="none" stroke="var(--blue)" stroke-width="2.4"/>`;
  for(const o of C.obs) g+=`<circle cx="${X(o[0])}" cy="${Y(o[1])}" r="4.5" fill="var(--ink)" stroke="var(--panel)" stroke-width="2"/>`;
  const leg=`<div class="dk-leg"><span><i class="dk-l1"></i>${fr?"Courbe ajustée":"Fitted curve"} ${dkDate(C.date)}</span><span><i class="dk-d1"></i>${fr?"Taux BAM":"BAM rates"} ${dkDate(C.date)}</span>${C.prev_fit?`<span><i class="dk-l2"></i>${fr?"Ajustée":"Fitted"} ${dkDate(C.prev_date)}</span><span><i class="dk-d2"></i>${fr?"Taux BAM":"BAM rates"} ${dkDate(C.prev_date)}</span>`:""}</div>`;
  return `<div class="pr-curve"><svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${fr?"Courbe BAM et ajustement Nelson-Siegel":"BAM curve and Nelson-Siegel fit"}">${g}</svg></div>${leg}`;
}
function dkResidSvg(){
  const fr=dkFr(), R=DESK.richcheap, W=760, H=230, ml=46, mr=12, mt=14, mb=48;
  const lim=Math.max(2, Math.ceil(Math.max(...R.map(r=>Math.abs(r.resid_bp)))));
  const Y=v=>mt+(lim-v)/(2*lim)*(H-mt-mb), bw=(W-ml-mr)/R.length;
  let g="";
  for(const v of [-lim,-lim/2,0,lim/2,lim]) g+=`<line x1="${ml}" x2="${W-mr}" y1="${Y(v)}" y2="${Y(v)}" stroke="var(--line)" ${v===0?'stroke-width="1.6"':''}/><text x="${ml-8}" y="${Y(v)+4}" text-anchor="end" font-size="11" fill="var(--muted)">${prNum(v,1)}</text>`;
  R.forEach((r,i)=>{ const x=ml+i*bw+bw*0.2, w=bw*0.6, y0=Y(0), y1=Y(r.resid_bp);
    g+=`<rect x="${x}" y="${Math.min(y0,y1)}" width="${w}" height="${Math.max(1,Math.abs(y1-y0))}" rx="3" fill="${r.resid_bp>=0?"var(--hike)":"var(--blue)"}"/>`;
    g+=`<text x="${x+w/2}" y="${H-mb+16}" text-anchor="middle" font-size="10.5" fill="var(--muted)">${r.echeance.slice(3)}</text>`;
    g+=`<text x="${x+w/2}" y="${r.resid_bp>=0?y1-5:y1+13}" text-anchor="middle" font-size="10.5" font-weight="700" fill="var(--ink)">${dkSign(r.resid_bp,1)}</text>`; });
  g+=`<text x="${ml}" y="${H-6}" font-size="11" fill="var(--muted)">${fr?"Échéance (mois/année). Au-dessus de 0 : cheap (taux plus élevé que la courbe) ; en dessous : rich.":"Maturity (month/year). Above 0: cheap (yield above the curve); below: rich."}</text>`;
  return `<div class="pr-curve"><svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${fr?"Écarts à la courbe ajustée, en points de base":"Residuals to the fitted curve, in basis points"}">${g}</svg></div>`;
}
function dkCurveTab(){
  const fr=dkFr(), F=DESK.fit;
  const rows=DESK.richcheap.map(r=>{
    const read = Math.abs(r.resid_bp)<1 ? (fr?"sur la courbe":"on the curve") : (r.resid_bp>0?"cheap":"rich");
    const anom = (r.z!=null && Math.abs(r.z)>=2) ? ` <span class="dk-tag">${fr?"inhabituel":"unusual"}</span>` : "";
    return `<tr><td><b>${dkEch(r.echeance)}</b></td><td>${dkRes(r.years)}</td><td>${dkPctNum(r.bam)}</td><td>${r.m<=365?(fr?"monétaire":"money-market"):(fr?"actuariel":"actuarial")}</td><td>${dkPctNum(r.act)}</td><td>${dkPctNum(r.fit)}</td>`
      +`<td><b>${dkBp(r.resid_bp)}</b></td><td>${r.mean_bp==null?"n.d.":dkBp(r.mean_bp)}</td><td>${r.z==null?(fr?`n.d. (${r.n_obs} obs.)`:`n/a (${r.n_obs} obs.)`):prNum(r.z,2).replace("-",DK_MINUS)+` <span class="dk-sub">(${r.n_obs})</span>`}</td><td>${read}${anom}</td></tr>`; });
  const head=[fr?"Échéance":"Maturity",fr?"Durée restante":"Time to maturity",fr?"Taux BAM":"BAM rate",fr?"Nature":"Type",fr?"Actuariel équiv.":"Actuarial equiv.",fr?"Ajusté NS":"NS fitted",fr?"Écart":"Residual",fr?"Écart moyen":"Mean residual","z-score",fr?"Lecture":"Reading"];
  const kv=[["τ",prNum(F.tau,2)+(fr?" ans":" years")],["β0",prNum(F.beta[0],3)],["β1",prNum(F.beta[1],3)],["β2",prNum(F.beta[2],3)],["RMSE",prNum(F.rmse_bp,2)+DK_NB+(fr?"pb":"bp")],[fr?"Historique":"History",`${F.n_days} ${fr?"séances depuis le":"sessions since"} ${dkDate(F.first_day)}`]];
  return `
    <section class="pr-sec"><h3>${fr?"Courbe BAM et ajustement Nelson-Siegel":"BAM curve and Nelson-Siegel fit"}</h3>
      <p class="dk-p">${fr?`Taux exprimés en actuariel équivalent (%). En pointillés : la courbe une semaine plus tôt.`:`Rates shown as actuarial equivalents (%). Dashed: the curve one week earlier.`}</p>
      ${dkCurveSvg()}</section>
    <section class="pr-sec"><h3>${fr?"Rich/cheap : écart de chaque ligne à la courbe ajustée":"Rich/cheap: each line's residual to the fitted curve"}</h3>
      ${dkResidSvg()}
      ${dkTbl(head,rows,"dk-num")}
      <dl class="dk-kv">${kv.map(([k,v])=>`<div><dt>${k}</dt><dd>${v}</dd></div>`).join("")}</dl></section>
    <section class="pr-sec"><h3>${fr?"Méthode":"Method"}</h3><ul>${(fr?[
      "Données : taux de référence des bons du Trésor publiés par BAM. Ce sont des taux de référence, pas des prix exécutables : un écart signale une ligne décalée par rapport au reste de la courbe, pas une opportunité garantie.",
      "Chaque point est ramené en taux actuariel base 365 (les points jusqu'à 1 an, monétaires base 360, sont convertis par l'équivalence (1 + t<sub>m</sub>·m/360) = (1 + t<sub>a</sub>)<sup>m/365</sup>, comme dans le pricer).",
      "Ajustement Nelson-Siegel : y(t) = β0 + β1·(1 − e<sup>−t/τ</sup>)/(t/τ) + β2·[(1 − e<sup>−t/τ</sup>)/(t/τ) − e<sup>−t/τ</sup>]. τ est cherché sur une grille de 600 valeurs entre 0,1 et 10 ans, les β par moindres carrés ordinaires pour chaque τ ; on retient la combinaison qui minimise la somme des carrés des écarts.",
      "τ est borné à 10 ans : sur l'historique, la qualité d'ajustement est la même qu'avec 30 ans (RMSE moyen 4,98 contre 4,91 pb), mais le niveau de long terme β0 reste cohérent (entre 4,4 et 5,2 %) au lieu de partir entre −7 et +5 %.",
      "Écart (pb) = taux observé − taux ajusté. Positif : la ligne rapporte plus que la courbe, elle est cheap. Négatif : elle est rich. Sous 1 pb en valeur absolue, l'écart est trop faible pour être interprété : la ligne est lue « sur la courbe ».",
      "z-score = (écart du jour − écart moyen de la ligne) / écart-type de ses écarts, sur toutes les séances où la ligne figure dans la courbe BAM (minimum 20). Il dit si l'écart du jour est inhabituel pour cette ligne ; « inhabituel » si |z| ≥ 2.",
      "Ce que vaut le signal : testé sur 124 séances (25/05 au 30/11/2026, lignes de plus d'un an), les écarts se referment très peu (environ 14 % en 20 séances) et sont surtout propres à chaque ligne. Un z-score élevé n'a pas prédit de retour fiable. C'est une carte de la courbe, pas un signal de trading.",
      "Vérifications automatiques : paramètres retrouvés exactement sur une courbe synthétique, et une ligne choquée de +10 pb ressort bien comme la plus cheap."
    ]:[
      "Data: Treasury bond reference rates published by BAM. These are reference rates, not executable prices: a residual flags a line that is out of line with the rest of the curve, not a guaranteed opportunity.",
      "Every point is converted to a 365-day actuarial rate (points up to 1 year, money-market on a 360-day basis, are converted through the equivalence (1 + r<sub>m</sub>·m/360) = (1 + r<sub>a</sub>)<sup>m/365</sup>, as in the pricer).",
      "Nelson-Siegel fit: y(t) = β0 + β1·(1 − e<sup>−t/τ</sup>)/(t/τ) + β2·[(1 − e<sup>−t/τ</sup>)/(t/τ) − e<sup>−t/τ</sup>]. τ is searched on a grid of 600 values between 0.1 and 10 years, the βs by ordinary least squares for each τ; the combination with the lowest sum of squared residuals is kept.",
      "τ is capped at 10 years: over the history the fit is as good as with 30 years (mean RMSE 4.98 vs 4.91 bp), but the long-run level β0 stays sensible (between 4.4% and 5.2%) instead of ranging from −7% to +5%.",
      "Residual (bp) = observed yield − fitted yield. Positive: the line yields more than the curve, it is cheap. Negative: it is rich. Under 1 bp in absolute value the residual is too small to interpret: the line reads \"on the curve\".",
      "z-score = (today's residual − the line's mean residual) / standard deviation of its residuals, over every session where the line appears in BAM's curve (minimum 20). It says whether today's residual is unusual for that line; \"unusual\" if |z| ≥ 2.",
      "What the signal is worth: tested over 124 sessions (25 May to 30 Nov 2026, lines beyond one year), residuals close very little (about 14% over 20 sessions) and are mostly specific to each line. A high z-score did not reliably predict a reversal. It is a map of the curve, not a trading signal.",
      "Automatic checks: parameters recovered exactly on a synthetic curve, and a line shocked by +10 bp comes out as the cheapest."
    ]).map(x=>`<li>${x}</li>`).join("")}</ul></section>`;
}

/* ---------- onglet 3 : adjudications ---------- */
function dkHistSvg(){
  const fr=dkFr(), A=DESK.auctions.slice().reverse(), W=760, H=230, ml=52, mr=12, mt=14, mb=40;
  const vmax=Math.max(...A.map(a=>a.bids))*1.08, bw=(W-ml-mr)/A.length;
  const Y=v=>H-mb-v/vmax*(H-mt-mb);
  const step = vmax>20000?5000:(vmax>8000?2000:1000);
  let g="";
  for(let v=0; v<=vmax; v+=step) g+=`<line x1="${ml}" x2="${W-mr}" y1="${Y(v)}" y2="${Y(v)}" stroke="var(--line)"/><text x="${ml-8}" y="${Y(v)+4}" text-anchor="end" font-size="11" fill="var(--muted)">${prNum(v,0)}</text>`;
  A.forEach((a,i)=>{ const x=ml+i*bw+bw*0.15, w=bw*0.7;
    g+=`<rect x="${x}" y="${Y(a.bids)}" width="${w}" height="${H-mb-Y(a.bids)}" rx="2" fill="var(--hl)"/>`;
    g+=`<rect x="${x+w*0.2}" y="${Y(a.allotted)}" width="${w*0.6}" height="${H-mb-Y(a.allotted)}" rx="2" fill="var(--accent)"/>`;
    if(i%3===0) g+=`<text x="${x+w/2}" y="${H-mb+15}" text-anchor="middle" font-size="10.5" fill="var(--muted)">${(dkFr()?dkDate(a.settle).slice(0,5):dkDate(a.settle).replace(/ \d{4}$/,""))}</text>`; });
  return `<div class="pr-curve"><svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${fr?"Montants soumis et levés par adjudication":"Bids and amounts raised per auction"}">${g}</svg></div>
    <div class="dk-leg"><span><i class="dk-b1"></i>${fr?"Soumis (MDH)":"Bids (MADm)"}</span><span><i class="dk-b2"></i>${fr?"Levé (MDH)":"Raised (MADm)"}</span></div>`;
}
function dkAuctionTab(){
  const fr=dkFr(), L=DESK.auctions;
  if(!L.length) return `<p>${fr?"Aucune adjudication disponible.":"No auction available."}</p>`;
  const a=L.find(x=>x.settle===DKS.settle)||L[0];
  const opts=L.map(x=>`<option value="${x.settle}" ${x===a?"selected":""}>${dkDate(x.settle)}</option>`).join("");
  const kpi=(k,v)=>`<div class="dk-kpi"><div class="pr-lab">${k}</div><div class="dk-kpi-v">${v}</div></div>`;
  const rows=a.rows.map(r=>{
    const pub = r.wavg==null ? "n.d." : (r.quote==="price" ? prNum(r.wavg,2)+DK_NB+"%" : dkPctNum(r.wavg,2));
    const lim = r.limit==null ? "n.d." : (r.quote==="price" ? prNum(r.limit,2)+DK_NB+"%" : dkPctNum(r.limit,2));
    const det=[];
    if(r.coupon!=null) det.push(`coupon ${prNum(r.coupon,2)}${DK_NB}%`);
    if(r.emission) det.push(`${fr?"émise le":"issued"} ${dkDate(r.emission)}`);
    if(r.formula) det.push(`${fr?"formule":"formula"} (${r.formula})`);
    if(r.accrued!=null) det.push(`${fr?"coupon couru":"accrued"} ${prNum(r.accrued,4)}${DK_NB}%`);
    if(r.na) det.push(r.na==="emission"?(fr?"taux non calculé : date d'émission officielle non disponible":"yield not computed: official issue date unavailable"):(fr?"taux non calculé : convention non vérifiée":"yield not computed: convention not verified"));
    return `<tr><td><b>${dkAucTenor(r.tenor)}</b></td><td>${dkEch(r.maturity)}${det.length?`<br><span class="dk-sub">${det.join(" · ")}</span>`:""}</td>`
      +`<td>${r.bids==null?"0":prNum(r.bids,0)}</td><td>${r.allotted?prNum(r.allotted,0):`<span class="dk-sub">${fr?"non servi":"not served"}</span>`}</td>`
      +`<td>${r.cover==null?"n.d.":prNum(r.cover,2)+"x"}</td><td>${pub}</td><td>${lim}</td>`
      +`<td><b>${r.tmp_off==null?(r.allotted?`<span class="dk-sub">${fr?"non publié":"not published"}</span>`:"n.d."):prPct(r.tmp_off)}</b></td><td class="${dkCls(r.chg_bp)}">${r.chg_bp==null?"n.d.":dkBp(r.chg_bp)}</td>`
      +`<td>${r.quote==="price"?(r.y_wavg==null?"n.d.":prPct(r.y_wavg)):`<span class="dk-sub">${fr?"= TMP":"= TMP"}</span>`}</td><td>${r.tail_bp==null?"n.d.":dkBp(r.tail_bp)}</td><td>${r.curve==null?"n.d.":prPct(r.curve)}</td><td><b>${dkBp(r.spread_bp)}</b></td></tr>`; });
  const head=[fr?"Maturité":"Tenor",fr?"Ligne":"Line",fr?"Soumis (MDH)":"Bids (MADm)",fr?"Retenu (MDH)":"Allotted (MADm)",fr?"Couverture":"Cover",fr?"Moyen pondéré publié":"Published average",fr?"Limite publiée":"Published limit",fr?"TMP officiel (DTFE)":"Official TMP (DTFE)",fr?"vs dernier TMP":"vs previous TMP",fr?"Taux AMMC recalculé":"Recomputed AMMC yield",fr?"Queue (AMMC)":"Tail (AMMC)",`${fr?"Courbe BAM du":"BAM curve of"} ${a.curve_date?dkDate(a.curve_date):"n.d."}`,fr?"Écart AMMC vs courbe":"AMMC spread to curve"];
  const hRows=L.map(x=>{ const served=x.rows.filter(r=>r.allotted).map(r=>dkAucTenor(r.tenor)).join(", ")||(fr?"aucune":"none");
    return `<tr class="${x===a?"on":""}"><td>${dkDate(x.settle)}</td><td>${prNum(x.bids,0)}</td><td>${prNum(x.allotted,0)}</td><td>${x.served==null?"n.d.":prNum(x.served*100,1)+DK_NB+"%"}</td><td>${served}</td></tr>`; });
  return `${dkPreAuction()}${dkSupply()}
    <h3 class="dk-h2">${fr?"Résultats des adjudications":"Auction results"}</h3>
    <div class="dk-pick"><label for="dk-settle">${fr?"Date de règlement":"Settlement date"}</label><select id="dk-settle">${opts}</select></div>
    <div class="dk-kpis">${kpi(fr?"Soumis":"Bids", prNum(a.bids,0)+DK_NB+(fr?"MDH":"MADm"))}${kpi(fr?"Levé":"Raised", prNum(a.allotted,0)+DK_NB+(fr?"MDH":"MADm"))}${kpi(fr?"Taux de satisfaction":"Served", a.served==null?"n.d.":prNum(a.served*100,1)+DK_NB+"%")}${kpi(fr?"Couverture globale":"Overall cover", a.allotted?prNum(a.bids/a.allotted,2)+"x":"n.d.")}</div>
    <section class="pr-sec"><h3>${fr?"Résultats par ligne":"Results by line"}</h3>
      <p class="dk-p">${a.src==="api"?(fr?"Source : API officielle de BAM (la page publique de BAM n'était pas joignable ; ces chiffres seront remplacés par ceux de la page au prochain rafraîchissement et tout écart sera signalé).":"Source: BAM's official API (BAM's public page was unreachable; these figures will be replaced by the page's at the next refresh and any difference will be flagged)."):(fr?"Source : page « Résultats des émissions de bons du Trésor » de BAM.":"Source: BAM's \"Treasury bond issuance results\" page.")}</p>
      ${a.dtfe?`<p class="dk-p">${fr?"TMP officiels : ":"Official TMPs: "}<a href="${a.dtfe.url}" target="_blank" rel="noopener">${fr?`résultat de l'adjudication du ${dkDate(a.dtfe.auction)} (DTFE)`:`result of the ${dkDate(a.dtfe.auction)} auction (DTFE)`}</a></p>`:`<p class="dk-p">${fr?"Le résultat officiel de la DTFE pour cette séance n'a pas pu être retrouvé en ligne : le TMP des lignes cotées en prix n'est pas affiché.":"The DTFE's official result for this session could not be found online: the TMP of price-quoted lines is not shown."}</p>`}
      ${dkTbl(head,rows,"dk-num")}</section>
    <section class="pr-sec"><h3>${fr?`Historique (${L.length} adjudications)`:`History (${L.length} auctions)`}</h3>${dkHistSvg()}
      ${dkTbl([fr?"Règlement":"Settlement",fr?"Soumis (MDH)":"Bids (MADm)",fr?"Levé (MDH)":"Raised (MADm)",fr?"Satisfaction":"Served",fr?"Maturités servies":"Tenors served"],hRows,"dk-num")}</section>
    <section class="pr-sec"><h3>${fr?"Méthode":"Method"}</h3><ul>${(fr?[
      "Source : résultats des émissions de bons du Trésor publiés par BAM, par date de règlement. Montants en millions de dirhams.",
      "TMP officiel : taux moyen pondéré retenu publié par la DTFE dans le résultat de chaque adjudication (PDF lu automatiquement). Il n'est affiché que si la ligne DTFE concorde avec la ligne BAM (même échéance, même coupon, même montant retenu, même prix moyen)  ; la concordance est vérifiée automatiquement à chaque mise à jour. Lignes à 13 et 26 semaines : BAM publie directement le taux, identique à celui de la DTFE.",
      "Écart entre le TMP officiel et le taux AMMC recalculé : nul pour les lignes monétaires, 2 pb au plus quand le premier coupon ne dépasse l'année que de quelques semaines, il atteint 5 à 29 pb pour les lignes émises avec un premier coupon long (premier coupon plus d'un an après la jouissance), et il grandit avec la longueur de ce premier coupon. La DTFE ne publie pas sa convention de calcul pour ces lignes ; aucune variante testée (coupon plein, prix pied de coupon, base 360, calendrier de l'émission) ne la reproduit. Le TMP officiel est donc affiché tel quel, et le taux AMMC sert aux comparaisons avec la courbe BAM, qui suit la même convention (la ligne 11/10/2032 ressort à 3,275 % en AMMC et figure à 3,280 % dans la courbe BAM).",
      "Couverture = soumis / retenu ; taux de satisfaction = retenu / soumis. Queue = taux limite − taux moyen pondéré (en pb) : plus elle est grande, plus le Trésor a dû aller chercher des offres chères pour servir le montant.",
      "Lignes à 13 et 26 semaines : BAM publie un taux, repris tel quel (taux monétaire). Autres lignes : BAM publie un prix pied de coupon. Le taux est obtenu en ajoutant le coupon couru puis en résolvant la formule de l'annexe II.2.N de la circulaire AMMC qui correspond à la ligne : (1) maturité initiale ≤ 1 an ; (2) ou (3) maturité résiduelle ≤ 1 an ; (4.1) ligne normale ; (4.2) et (4.3) ligne à premier coupon long. Ce sont les formules du pricer du site, vérifiées à l'identique.",
      "Calendrier des coupons : premier coupon au premier anniversaire de l'échéance situé au moins un an après l'émission (premier coupon long sinon), puis chaque année. Coupon couru = coupon × jours depuis l'émission ou le coupon précédent / A, avec A = 366 si la période de coupon en cours contient un 29 février, 365 sinon. Cette règle reproduit au centime les 50 coupons courus publiés par le Trésor dans 20 communiqués d'émission (juin à novembre 2026) ; un premier coupon court, ou A pris sur l'année civile, ne les reproduit pas.",
      "Dates d'émission : celles des communiqués d'émission du Trésor (ligne citée avec son code ISIN). Une ligne absente de ces communiqués n'est calculée que si elle était déjà servie deux ans avant le règlement : son premier coupon est alors forcément passé et son calendrier est standard. Sinon le taux n'est pas calculé (n.d.) plutôt qu'estimé.",
      "Contrôle : la ligne 11/10/2032 (émise le 19/10/2026, premier coupon long, formule 4.3, A = 366) adjugée au prix moyen de 97,93 % le 16/11/2026 ressort à 3,275 %, et BAM publie cette ligne à 3,280 % dans sa courbe de référence du 27/11/2026.",
      "Écart vs courbe = taux moyen − taux de la courbe de référence BAM du dernier jour ouvré avant le règlement, interpolé à la maturité résiduelle de la ligne avec les règles du pricer.",
      "Vérifications automatiques à chaque mise à jour : les 50 coupons courus du Trésor reproduits au centime, sommes des lignes égales au total publié par BAM, queue ≥ 0, couverture ≥ 1, et chaque prix recalculé au taux obtenu par le pricer du site redonne le prix publié plus le coupon couru (écart < 10<sup>−8</sup>), avec la même formule et le même A."
    ]:[
      "Source: Treasury bond issuance results published by BAM, by settlement date. Amounts in MAD millions.",
      "Official TMP: weighted average yield allotted, published by the DTFE in each auction result (PDF read automatically). It is shown only when the DTFE line matches the BAM line (same maturity, coupon, allotted amount and average price); the match is checked automatically at every update. 13- and 26-week lines: BAM publishes the rate directly, identical to the DTFE's.",
      "Gap between the official TMP and the recomputed AMMC yield: zero for money-market lines, 2 bp at most when the first coupon exceeds a year by only a few weeks, it reaches 5 to 29 bp for lines issued with a long first coupon (first coupon more than a year after the start date), and grows with the length of that first coupon. The DTFE does not publish its convention for these lines; no tested variant (full coupon, clean price, 360-day basis, issue-date calendar) reproduces it. The official TMP is therefore shown as is, and the AMMC yield is used for comparisons with the BAM curve, which follows the same convention (the 11/10/2032 line comes out at 3.275% in AMMC and sits at 3.280% in the BAM curve).",
      "Cover = bids / allotted; served = allotted / bids. Tail = stop-out yield − weighted average yield (in bp): the larger it is, the further the Treasury had to go into expensive bids to fill the amount.",
      "13- and 26-week lines: BAM publishes a rate, used as is (money-market rate). Other lines: BAM publishes a clean price. The yield is obtained by adding accrued interest and solving the formula of annex II.2.N of the AMMC circular that fits the line: (1) initial maturity ≤ 1 year; (2) or (3) residual maturity ≤ 1 year; (4.1) standard line; (4.2) and (4.3) long-first-coupon line. These are the site pricer's formulas, checked to match exactly.",
      "Coupon calendar: first coupon on the first anniversary of the maturity date falling at least one year after issue (long first coupon otherwise), then yearly. Accrued interest = coupon × days since issue or the previous coupon / A, with A = 366 if the current coupon period contains a 29 February, 365 otherwise. This rule reproduces to the centime the 50 accrued coupons the Treasury published in 20 issuance notices (June to November 2026); a short first coupon, or A taken on the calendar year, does not.",
      "Issue dates: from the Treasury's issuance notices (line quoted with its ISIN). A line missing from those notices is only computed if it was already allotted two years before settlement: its first coupon has then necessarily passed and its calendar is standard. Otherwise the yield is not computed (n/a) rather than estimated.",
      "Check: the 11/10/2032 line (issued 19/10/2026, long first coupon, formula 4.3, A = 366) allotted at an average price of 97.93% on 16/11/2026 comes out at 3.275%, and BAM publishes that line at 3.280% in its 27/11/2026 reference curve.",
      "Spread to curve = average yield − the BAM reference curve of the last business day before settlement, interpolated at the line's residual maturity with the pricer's rules.",
      "Automatic checks at every update: the Treasury's 50 accrued coupons reproduced to the centime, line sums equal BAM's published total, tail ≥ 0, cover ≥ 1, and every price repriced at the computed yield by the site's pricer returns the published price plus accrued interest (error < 10<sup>−8</sup>), with the same formula and the same A."
    ]).map(x=>`<li>${x}</li>`).join("")}</ul></section>`;
}

/* ---------- rendu ---------- */
/* avertissement visible si la courbe n'a pas bouge depuis plus de 6 jours (week-end et jour ferie compris) */
function dkStale(){
  const age=Math.floor((Date.now()-new Date(DESK.asof+"T00:00:00").getTime())/864e5);
  if(!(age>6)) return "";
  return `<div class="dk-stale" role="alert">${dkFr()?`Attention : données en retard. La dernière courbe BAM date du ${dkDate(DESK.asof)} (il y a ${age} jours).`:`Warning: data is late. The latest BAM curve is dated ${dkDate(DESK.asof)} (${age} days ago).`}</div>`;
}
function renderDesk(){
  const fr=dkFr(), el=document.getElementById("desk");
  if(typeof DESK==="undefined" || !DESK){ el.innerHTML=pageShell(fr?"Outil":"Tool", fr?"Desk taux MAD":"MAD rates desk", "", `<p>${fr?"Données indisponibles.":"Data unavailable."}</p>`); return; }
  const body = DKS.tab==="curve" ? dkCurveTab()+dkEbond() : (DKS.tab==="auctions" ? dkAuctionTab() : (DKS.tab==="carry" ? dkCarryTab() : (DKS.tab==="liq" ? dkLiqTab() : dkNoteTab())));
  const TT={note:fr?"Note du matin":"Morning note",curve:fr?"Courbe et rich/cheap":"Curve and rich/cheap",auctions:fr?"Adjudications du Trésor":"Treasury auctions",carry:fr?"Portage et roll-down":"Carry and roll-down",liq:fr?"Liquidité du marché monétaire":"Money-market liquidity"};
  el.innerHTML=pageShell(fr?"Outils pour le desk taux":"Tools for the rates desk", TT[DKS.tab]||TT.note,
    fr?`Recalculé automatiquement à partir des publications de Bank Al-Maghrib et de la Direction du Trésor. Courbe BAM au ${dkDate(DESK.asof)}, page générée le ${dkDate(DESK.built)}. Méthode et sources détaillées sur la page Méthodologie.`
      :`Recomputed automatically from Bank Al-Maghrib's and the Treasury's publications. BAM curve as of ${dkDate(DESK.asof)}, page generated on ${dkDate(DESK.built)}. Method and sources in detail on the Methodology page.`,
    `${dkStale()}${dkIntro(DK_INTRO[DKS.tab]?DKS.tab:"note")}<div id="dk-body">${body}</div>`);
  const c=document.getElementById("dk-copy"); if(c) c.addEventListener("click",dkCopy);
  const s=document.getElementById("dk-settle"); if(s) s.addEventListener("change",()=>{ DKS.settle=s.value; renderDesk(); });
  const hz=document.getElementById("dk-h"); if(hz) hz.addEventListener("change",()=>{ DKC.h=hz.value; renderDesk(); });
  const fi=document.getElementById("dk-fin"); if(fi) fi.addEventListener("change",()=>{ const v=parseFloat(fi.value); if(isFinite(v)){ DKC.fin=v; renderDesk(); } });
}

/* ---------- DTFE : seance a venir, offre du Tresor, E-Bond, portage & roll-down, liquidite ---------- */
function dkIso2Ech(iso){ const [y,m,d]=iso.split("-"); return dkEch(`${d}/${m}/${y}`); }
function dkPreAuction(){
  const fr=dkFr(), P=DESK.preauction; if(!P) return "";
  const rows=P.lines.map(l=>{
    const eb=l.ebond&&l.ebond.sell!=null?`${prNum(l.ebond.sell,2)} / ${prNum(l.ebond.buy,2)}${DK_NB}%`:"n.d.";
    const ls=l.last_served;
    const hist=l.history.filter(h=>h.bids).slice(0,4).map(h=>`${dkDate(h.auction)} : ${h.allotted?prNum(h.allotted,0):"0"} / ${prNum(h.bids,0)}${h.tmp!=null?(fr?" à ":" at ")+dkPctNum(h.tmp):""}`).join("<br>");
    return `<tr><td><b>${fr?l.tenor:dkAucTenor(l.tenor)}</b><br><span class="dk-sub">${l.isin||(fr?"nouvelle ligne":"new line")}</span></td>`
      +`<td>${dkIso2Ech(l.maturity)}<br><span class="dk-sub">coupon ${prNum(l.coupon,2)}${DK_NB}%${l.first_coupon&&l.first_coupon>l.jouissance?` · ${fr?"1er coupon":"1st coupon"} ${dkDate(l.first_coupon)}`:""}</span></td>`
      +`<td>${l.cc==null?"n.d.":prNum(l.cc,2)}</td><td>${eb}${l.ebond?`<br><span class="dk-sub">${dkDate(l.ebond.date)}</span>`:""}</td>`
      +`<td>${l.curve==null?"n.d.":prPct(l.curve)}<br><span class="dk-sub">${l.curve_kind==="mon"?(fr?"monétaire":"money-market"):(fr?"actuariel":"actuarial")}</span></td>`
      +`<td>${ls?dkPctNum(ls.tmp)+`<br><span class="dk-sub">${dkDate(ls.auction)}</span>`:"n.d."}</td><td class="dk-hist">${hist||"n.d."}</td></tr>`; });
  const head=[fr?"Maturité":"Tenor",fr?"Ligne":"Line",fr?"Coupon couru (DH / 100 000)":"Accrued (MAD / 100,000)",fr?"E-Bond vente / achat":"E-Bond offer / bid",fr?"Courbe BAM":"BAM curve",fr?"Dernier TMP de la ligne":"Line's last TMP",fr?"Dernières séances (retenu / soumis, MDH)":"Recent sessions (allotted / bids, MADm)"];
  const status=P.pending?(fr?"Résultat publié par la DTFE (ci-dessous) ; Bank Al-Maghrib le publiera au règlement.":"Result published by the DTFE (below); Bank Al-Maghrib will publish it on settlement."):(P.result_published?(fr?"Résultat publié : voir le tableau des résultats ci-dessous.":"Result published: see the results table below."):(fr?"Résultat pas encore publié.":"Result not yet published."));
  let pend="";
  if(P.pending){
    const pr=P.pending.rows.map(r=>`<tr><td><b>${dkIso2Ech(r.maturity)}</b><br><span class="dk-sub">coupon ${prNum(r.coupon,2)}${DK_NB}%</span></td><td>${r.bids==null?"0":prNum(r.bids,0)}</td><td>${r.allotted?prNum(r.allotted,0):`<span class="dk-sub">${fr?"non servi":"not served"}</span>`}</td><td>${r.allotted&&r.pmp!=null?prNum(r.pmp,2)+DK_NB+"%":"n.d."}</td><td><b>${r.tmp==null?"n.d.":dkPctNum(r.tmp)}</b></td><td class="${dkCls(r.chg_bp)}">${r.chg_bp==null?"n.d.":dkBp(r.chg_bp)}</td></tr>`);
    pend=`<p class="dk-p"><b>${fr?"Résultat (lignes à coupon)":"Result (coupon lines)"}</b> : <a href="${P.pending.url}" target="_blank" rel="noopener">${fr?"communiqué de la DTFE":"DTFE notice"}</a></p>`+dkTbl([fr?"Ligne":"Line",fr?"Soumis (MDH)":"Bids (MADm)",fr?"Retenu (MDH)":"Allotted (MADm)",fr?"Prix moyen":"Average price",fr?"TMP officiel":"Official TMP",fr?"vs dernier TMP":"vs previous TMP"],pr,"dk-num");
  }
  return `<section class="pr-sec"><h3>${fr?`Séance du ${dkDate(P.seance)}`:`Session of ${dkDate(P.seance)}`}</h3>
    <p class="dk-p">${fr?`Maturités annoncées par la DTFE : ${P.tenors}. Règlement le ${dkDate(P.settle)}. ${status} Courbe BAM du ${dkDate(P.curve_date)}, interpolée à la maturité résiduelle au règlement.`:`Settlement on ${dkDate(P.settle)}. ${status} BAM curve of ${dkDate(P.curve_date)}, interpolated at the residual maturity on settlement.`} <a href="${P.url}" target="_blank" rel="noopener">${fr?"Communiqué de la DTFE":"DTFE notice"}</a></p>
    ${dkTbl(head,rows,"dk-num")}${pend}</section>`;
}
function dkSupply(){
  const fr=dkFr(), S=DESK.supply; if(!S||!S.length) return "";
  const MF=["janv.","févr.","mars","avr.","mai","juin","juil.","août","sept.","oct.","nov.","déc."];
  const lab=m=>{ const [y,mm]=m.split("-").map(Number); return fr?`${MF[mm-1]} ${y}`:`${DK_MON[mm-1]} ${y}`; };
  const rows=S.map(r=>`<tr><td><b>${lab(r.month)}</b></td><td>${r.lo==null?(fr?"non publié":"not published"):(r.url?`<a href="${r.url}" target="_blank" rel="noopener">${prNum(r.lo,1)} ${fr?"à":"to"} ${prNum(r.hi,1)}</a>`:`${prNum(r.lo,1)} ${fr?"à":"to"} ${prNum(r.hi,1)}`)}</td><td>${prNum(r.raised,2)}</td><td>${r.n}</td></tr>`);
  return `<section class="pr-sec"><h3>${fr?"Offre du Trésor : besoin annoncé et montant levé":"Treasury supply: announced need and amount raised"}</h3>
    <p class="dk-p">${fr?"Chaque début de mois, la DTFE annonce une fourchette de montant à lever par adjudication. Montant levé : somme des montants retenus publiés par BAM, par mois de règlement. Les deux ne coïncident pas toujours (la DTFE ne précise pas la convention de date, et l'annonce est prévisionnelle) : le tableau les met côte à côte sans en déduire de « reste à lever ».":"At the start of each month the DTFE announces a range to raise through auctions. Amount raised: sum of the allotted amounts published by BAM, by settlement month. The two do not always match (the DTFE does not state its date convention, and the announcement is a forecast): the table shows them side by side without inferring an \"amount left to raise\"."}</p>
    ${dkTbl([fr?"Mois":"Month",fr?"Besoin annoncé (MMDH)":"Announced need (MADbn)",fr?"Levé (MMDH)":"Raised (MADbn)",fr?"Adjudications":"Auctions"],rows,"dk-num")}</section>`;
}
function dkEbond(){
  const fr=dkFr(), E=DESK.ebond; if(!E) return "";
  const rows=E.rows.map(r=>`<tr><td><b>${dkIso2Ech(r.maturity)}</b><br><span class="dk-sub">${r.isin}</span></td><td>${prNum(r.coupon,2)}${DK_NB}%</td><td>${dkPctNum(r.sell,2)}</td><td>${dkPctNum(r.buy,2)}</td><td>${r.mid==null?"n.d.":dkPctNum(r.mid,3)}</td><td><b>${r.spread_bp==null?"n.d.":prNum(r.spread_bp,0)+DK_NB+(fr?"pb":"bp")}</b></td><td>${r.min_mdh}</td><td>${r.bam==null?"n.d.":dkPctNum(r.bam,2)}</td><td>${r.bam==null||r.mid==null?"n.d.":dkBp((r.mid-r.bam)*100)}</td><td class="${dkCls(r.d1w_bp)}">${dkBp(r.d1w_bp)}</td></tr>`);
  const H=E.history, avg=H.length?H.reduce((s,x)=>s+x.avg_spread_bp,0)/H.length:null, today=H.length?H[H.length-1].avg_spread_bp:null;
  return `<section class="pr-sec"><h3>${fr?"Marché secondaire : cotations E-Bond Maroc":"Secondary market: E-Bond Maroc quotes"}</h3>
    <p class="dk-p">${fr?`Meilleurs taux affichés par les intermédiaires en valeurs du Trésor à la clôture du ${dkDate(E.date)} (publication de la DTFE). Taux à la vente : l'IVT vend à ce taux (le plus bas) ; taux à l'achat : il achète à ce taux. La fourchette mesure la liquidité de la ligne : plus elle est large, plus un aller-retour coûte cher. Fourchette moyenne du jour : ${today==null?"n.d.":prNum(today,1)} pb, contre ${avg==null?"n.d.":prNum(avg,1)} pb en moyenne sur ${E.n_days} séances depuis le ${dkDate(E.first)}.`:`Best yields shown by the Treasury dealers at the close of ${dkDate(E.date)} (DTFE publication). Offer yield: the dealer sells at this yield (the lower one); bid yield: it buys at this yield. The spread measures the line's liquidity: the wider it is, the more a round trip costs. Average spread today: ${today==null?"n/a":prNum(today,1)} bp, vs ${avg==null?"n/a":prNum(avg,1)} bp on average over ${E.n_days} sessions since ${dkDate(E.first)}.`} <a href="${E.url}" target="_blank" rel="noopener">${fr?"Communiqué du jour":"Today's notice"}</a></p>
    ${dkTbl([fr?"Échéance":"Maturity","Coupon",fr?"Vente":"Offer",fr?"Achat":"Bid",fr?"Milieu":"Mid",fr?"Fourchette":"Spread",fr?"Min. coté (MDH)":"Min. size (MADm)",fr?"Taux BAM":"BAM rate",fr?"Milieu − BAM":"Mid − BAM",fr?"Milieu, 1 sem.":"Mid, 1 wk"],rows,"dk-num")}</section>`;
}
const DKC={ h:"30", fin:null };
function dkCarryTab(){
  const fr=dkFr(), C=DESK.carry; if(!C) return `<p>${fr?"Données indisponibles.":"Data unavailable."}</p>`;
  if(DKC.fin==null) DKC.fin=C.fin_default!=null?C.fin_default:2.25;
  const h=+DKC.h, f=DKC.fin/100;
  const calc=C.rows.filter(r=>r.roll_bp[DKC.h]!=null).map(r=>{
    const y=r.y_act/100, D=r.dmod;
    const carryPct=(y*h/365 - f*h/360)*100;          // revenu net sur l'horizon, en % du prix
    const rollPct=r.roll_bp[DKC.h]/100*D;             // gain de prix du roll-down, en %
    const tot=carryPct+rollPct;
    const fmax=(y*h/365+rollPct/100)*360/h*100;   // financement (base 360) qui annule le rendement sur l'horizon
    return Object.assign({},r,{carryPct,rollPct,tot,fmax,carryBp:carryPct/D*100,be:tot/D*100}); }).sort((a,b)=>b.tot-a.tot);
  const rows=calc.map(r=>`<tr><td><b>${dkEch(r.echeance)}</b></td><td>${dkRes(r.years)}</td><td>${dkPctNum(r.y_act)}</td><td>${r.coupon==null?`<span class="dk-sub">${fr?"≈ taux":"≈ yield"}</span>`:prNum(r.coupon,2)+DK_NB+"%"}</td><td>${prNum(r.dmod,2)}</td>`
    +`<td class="${dkCls(r.roll_bp[DKC.h])}">${dkBp(r.roll_bp[DKC.h])}</td><td class="${dkCls(r.carryBp)}">${dkBp(r.carryBp)}</td><td><b>${dkBp(r.be)}</b></td><td class="${dkCls(r.tot)}"><b>${dkSign(r.tot,2)}${DK_NB}%</b></td><td><b>${dkPctNum(r.fmax,2)}</b></td></tr>`);
  const head=[fr?"Échéance":"Maturity",fr?"Durée restante":"Time to maturity",fr?"Taux actuariel":"Actuarial yield","Coupon",fr?"Duration mod.":"Mod. duration","Roll-down",fr?"Portage":"Carry",fr?"Point mort":"Breakeven",fr?"Rendement sur l'horizon":"Horizon return",fr?"Repo maximal":"Max repo rate"];
  return `
    <div class="dk-pick dk-carry-in"><label for="dk-h">${fr?"Horizon":"Horizon"}</label><select id="dk-h"><option value="30" ${DKC.h==="30"?"selected":""}>${fr?"1 mois (30 j)":"1 month (30 d)"}</option><option value="91" ${DKC.h==="91"?"selected":""}>${fr?"3 mois (91 j)":"3 months (91 d)"}</option></select>
      <label for="dk-fin">${fr?"Taux de financement (%)":"Funding rate (%)"}</label><input id="dk-fin" type="number" step="0.01" value="${DKC.fin.toFixed(3)}"></div>
    <section class="pr-sec"><h3>${fr?"Ce que rapporte chaque ligne si la courbe ne bouge pas":"What each line earns if the curve does not move"}</h3>
      <p class="dk-p">${fr?`Courbe BAM du ${dkDate(C.date)}. Financement par défaut : MONIA du ${dkDate(C.fin_date)} (${dkPctNum(C.fin_default)}), à remplacer par le taux de repo obtenu pour l'opération (il varie selon la contrepartie). Repo maximal : le taux de financement à partir duquel la ligne perd de l'argent sur l'horizon, à comparer directement avec le taux proposé. Classement par rendement sur l'horizon. Point mort : de combien le taux de la ligne peut monter sur l'horizon avant que la position perde de l'argent.`:`BAM curve of ${dkDate(C.date)}. Default funding: MONIA of ${dkDate(C.fin_date)} (${dkPctNum(C.fin_default)}), to be replaced by the repo rate obtained for the trade (it varies by counterparty). Max repo rate: the funding rate above which the line loses money over the horizon, to compare directly with the rate quoted. Ranked by horizon return. Breakeven: how far the line's yield can rise over the horizon before the position loses money.`}</p>
      ${dkTbl(head,rows,"dk-num")}</section>
    <section class="pr-sec"><h3>${fr?"Méthode":"Method"}</h3><ul>${(fr?[
      "Roll-down : en vieillissant, la ligne descend le long de la courbe. Roll-down = taux à sa maturité résiduelle aujourd'hui − taux de la courbe à la maturité résiduelle moins l'horizon (interpolation du pricer, taux ramenés en actuariel base 365). Positif : le taux baisse en vieillissant, la ligne gagne du prix.",
      "Portage (en % du prix) = taux actuariel × jours/365 − taux de financement × jours/360 (financement monétaire, base 360). Affiché aussi en points de base de taux : portage en % / duration modifiée.",
      "Rendement sur l'horizon ≈ portage + roll-down × duration modifiée. Point mort = rendement sur l'horizon / duration modifiée, en pb.",
      "Repo maximal = (taux actuariel × jours/365 + roll-down × duration modifiée) × 360/jours. Il ne dépend pas du taux de financement saisi, et suppose lui aussi une courbe inchangée.",
      "Duration modifiée : coupons annuels aux dates anniversaires de l'échéance, coupon de la ligne tiré des cotations E-Bond (même échéance) ; sans cotation, coupon pris égal au taux (titre au pair, signalé « ≈ taux »). Lignes à un an ou moins : titre monétaire.",
      "Hypothèses : courbe inchangée sur l'horizon, approximation au premier ordre (sans convexité), pas de coupon détaché pendant l'horizon pris en compte séparément. C'est un outil de classement, pas une valorisation."
    ]:[
      "Roll-down: as it ages, the line slides down the curve. Roll-down = yield at its residual maturity today − curve yield at the residual maturity minus the horizon (pricer interpolation, yields converted to 365-day actuarial). Positive: the yield falls as it ages, the line gains price.",
      "Carry (in % of price) = actuarial yield × days/365 − funding rate × days/360 (money-market funding, 360-day basis). Also shown in basis points of yield: carry in % / modified duration.",
      "Horizon return ≈ carry + roll-down × modified duration. Breakeven = horizon return / modified duration, in bp.",
      "Max repo rate = (actuarial yield × days/365 + roll-down × modified duration) × 360/days. It does not depend on the funding rate entered, and also assumes an unchanged curve.",
      "Modified duration: annual coupons on the maturity's anniversaries, coupon taken from the E-Bond quotes (same maturity); without a quote, coupon set equal to the yield (par bond, flagged \"≈ yield\"). Lines of one year or less: money-market instrument.",
      "Assumptions: unchanged curve over the horizon, first-order approximation (no convexity), no separate treatment of a coupon paid during the horizon. It is a ranking tool, not a valuation."
    ]).map(x=>`<li>${x}</li>`).join("")}</ul></section>`;
}
function dkLiqSvg(days){
  const fr=dkFr(), W=760, H=220, ml=50, mr=12, mt=14, mb=34; if(!days.length) return "";
  const mx=Math.max(...days.map(d=>d.amount)), bw=(W-ml-mr)/days.length, Y=v=>H-mb-v/mx*(H-mt-mb);
  let g=""; const step=Math.pow(10,Math.floor(Math.log10(mx||1)));
  for(let v=0; v<=mx; v+=step*(mx/step>5?2:1)) g+=`<line x1="${ml}" x2="${W-mr}" y1="${Y(v)}" y2="${Y(v)}" stroke="var(--line)"/><text x="${ml-6}" y="${Y(v)+4}" text-anchor="end" font-size="11" fill="var(--muted)">${prNum(v,0)}</text>`;
  days.forEach((d,i)=>{ const x=ml+i*bw+bw*0.15, w=bw*0.7;
    g+=`<rect x="${x}" y="${Y(d.pension)}" width="${w}" height="${H-mb-Y(d.pension)}" fill="var(--blue)"/><rect x="${x}" y="${Y(d.amount)}" width="${w}" height="${Y(d.pension)-Y(d.amount)}" fill="var(--hike)"/>`;
    if(i%Math.ceil(days.length/8)===0) g+=`<text x="${x+w/2}" y="${H-12}" text-anchor="middle" font-size="10.5" fill="var(--muted)">${d.date.slice(8)}/${d.date.slice(5,7)}</text>`; });
  return `<div class="pr-curve"><svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${fr?"Placements quotidiens du Trésor, en MDH":"Daily Treasury placements, MADm"}">${g}</svg></div><div class="dk-leg"><span><i class="dk-sq" style="background:var(--blue)"></i>${fr?"avec prise en pension":"repo"}</span><span><i class="dk-sq" style="background:var(--hike)"></i>${fr?"en blanc (sans garantie)":"unsecured"}</span></div>`;
}
function dkLiqTab(){
  const fr=dkFr(), L=DESK.liquidity; if(!L) return `<p>${fr?"Données indisponibles.":"Data unavailable."}</p>`;
  const pol=L.policy.rate, mon={}; (L.monia||[]).forEach(m=>mon[m.date]=m);
  const days=L.days.slice(-40);
  const rows=days.slice().reverse().map(d=>{ const m=mon[d.date];
    return `<tr><td>${dkDate(d.date)}</td><td><b>${prNum(d.amount,0)}</b></td><td>${prNum(d.pension,0)}</td><td>${prNum(d.blanc,0)}</td><td>${d.ops}</td><td>${dkPctNum(d.rate,3)}</td><td>${m?dkPctNum(m.monia):"n.d."}</td><td>${dkBp((d.rate-pol)*100)}</td></tr>`; });
  const ops=L.ops.slice(0,15).map(o=>`<tr><td>${dkDate(o.settle)}</td><td>${o.kind==="pension"?(fr?"pension":"repo"):(fr?"blanc":"unsecured")}</td><td>${o.days} ${fr?"j":"d"}</td><td>${prNum(o.amount,0)}</td><td>${dkPctNum(o.rate,2)}</td></tr>`);
  return `
    <section class="pr-sec"><h3>${fr?"Placements des excédents du Trésor":"Treasury cash placements"}</h3>
      <p class="dk-p">${fr?`Chaque jour, le Trésor place sa trésorerie excédentaire auprès des banques, en pension (contre titres) ou en blanc (sans garantie). Ces placements apportent de la liquidité au marché monétaire et donnent un taux de marché quotidien. Taux directeur : ${dkPctNum(pol,2)}. Source : communiqués de la DTFE, ${L.days.length} jours depuis le ${L.days.length?dkDate(L.days[0].date):""}.`:`Every day the Treasury lends its excess cash to banks, through repo (against securities) or unsecured. These placements add liquidity to the money market and give a daily market rate. Policy rate: ${dkPctNum(pol,2)}. Source: DTFE notices, ${L.days.length} days since ${L.days.length?dkDate(L.days[0].date):""}.`}</p>
      ${dkLiqSvg(days)}
      ${dkTbl([fr?"Règlement":"Settlement",fr?"Total placé (MDH)":"Total placed (MADm)",fr?"En pension":"Repo",fr?"En blanc":"Unsecured",fr?"Opérations":"Operations",fr?"Taux moyen pondéré":"Weighted rate","MONIA",fr?"Taux moyen − directeur":"Rate − policy"],rows,"dk-num")}</section>
    <section class="pr-sec"><h3>${fr?"Dernières opérations":"Latest operations"}</h3>
      ${dkTbl([fr?"Règlement":"Settlement",fr?"Nature":"Type",fr?"Durée":"Term",fr?"Montant (MDH)":"Amount (MADm)",fr?"Taux":"Rate"],ops,"dk-num")}</section>
    <section class="pr-sec"><h3>${fr?"Méthode":"Method"}</h3><ul>${(fr?[
      "Chaque communiqué de placement est lu et contrôlé : la durée doit correspondre à l'écart entre les dates de règlement et d'échéance. Un communiqué incohérent n'est pas retenu (cas du 30/10/2026, échéance publiée « 02 octobre » pour un placement de 3 jours).",
      "Taux moyen pondéré du jour = moyenne des taux des opérations réglées ce jour-là, pondérée par les montants."
    ]:[
      "Each placement notice is read and checked: the term must match the gap between settlement and maturity dates. An inconsistent notice is not kept (case of 30/10/2026, maturity published as \"02 October\" for a 3-day placement).",
      "Daily weighted rate = average of the rates of the operations settled that day, weighted by amount."
    ]).map(x=>`<li>${x}</li>`).join("")}</ul></section>`;
}

/* ---------- presentation de chaque outil : utilite, lecture, limite ---------- */
const DK_INTRO={
 note:{
  fr:["Savoir en une minute ce qui a bougé et ce qui arrive, avant d'ouvrir les marchés.",
      ["Gagner le temps passé à rassembler courbe, MONIA, adjudications et marchés internationaux","Préparer le point du matin : le bouton « Copier la note » donne un texte prêt à envoyer"],
      ["Lire d'abord la tendance de la courbe, puis la prochaine adjudication","Vert : hausse. Rouge : baisse. 1 pb = 0,01 point de taux"],
      "La note décrit les chiffres, elle ne donne pas d'avis. L'interprétation reste au trader. Chaque donnée porte sa date : certaines séries internationales ont quelques jours de retard."],
  en:["Know in one minute what moved and what is coming, before the market opens.",
      ["Saves the time spent gathering the curve, MONIA, auctions and international markets","Prepares the morning briefing: \"Copy note\" gives a text ready to send"],
      ["Read the curve trend first, then the next auction","Green: up. Red: down. 1 bp = 0.01 point of yield"],
      "The note describes the figures, it gives no view. Interpretation stays with the trader. Every figure carries its date: some international series lag by a few days."]},
 auctions:{
  fr:["Préparer sa soumission avant la séance, puis juger le résultat.",
      ["Réunir sur une page les lignes offertes, les cotations, le niveau de la courbe et l'historique de chaque ligne","Voir l'appétit du marché : montants demandés contre montants servis"],
      ["TMP : taux moyen pondéré retenu par le Trésor (chiffre officiel de la DTFE)","Couverture : demande divisée par montant servi. Plus elle est haute, plus la demande dépasse ce que le Trésor a pris","Queue : écart entre le dernier taux servi et le taux moyen"],
      "Le besoin mensuel annoncé est une prévision du Trésor, le montant réellement levé peut s'en écarter. Le taux recalculé (AMMC) diffère du TMP officiel sur les lignes à premier coupon long."],
  en:["Prepare the bid before the session, then judge the result.",
      ["Puts on one page the lines offered, the quotes, the curve level and each line's history","Shows market appetite: amounts bid against amounts allotted"],
      ["TMP: weighted average yield accepted by the Treasury (official DTFE figure)","Cover: bids divided by allotted amount. The higher it is, the more demand exceeds what the Treasury took","Tail: gap between the last accepted yield and the average"],
      "The announced monthly need is a Treasury forecast, the amount actually raised can differ. The recomputed (AMMC) yield differs from the official TMP on long-first-coupon lines."]},
 curve:{
  fr:["Voir quelle ligne rapporte plus ou moins que ses voisines, et ce qu'il en coûte de la traiter.",
      ["Choisir la ligne à acheter quand plusieurs maturités proches conviennent","Situer une ligne avant de la coter ou avant sa réémission","Mesurer la liquidité avec les fourchettes E-Bond"],
      ["Cheap (écart positif) : la ligne rapporte plus que la courbe lissée. Rich (négatif) : moins","Comparer l'écart à la fourchette achat/vente : un écart plus petit que la fourchette ne couvre pas un aller-retour"],
      "Ce n'est pas un signal de trading : sur 6 mois d'historique, les écarts persistent et se résorbent très lentement, et l'étiquette « anomalie » n'a pas prédit de retour vers la courbe. Les taux BAM sont des références, pas des prix garantis."],
  en:["See which line yields more or less than its neighbours, and what it costs to trade it.",
      ["Pick the line to buy when several nearby maturities would do","Place a line before quoting it or before it is reopened","Measure liquidity with the E-Bond spreads"],
      ["Cheap (positive residual): the line yields more than the smoothed curve. Rich (negative): less","Compare the residual with the bid/offer spread: a residual smaller than the spread does not pay for a round trip"],
      "Not a trading signal: over 6 months of history, residuals persist and close very slowly, and the \"anomaly\" flag did not predict a return to the curve. BAM rates are references, not guaranteed prices."]},
 carry:{
  fr:["Comparer ce que rapporte chaque ligne si la courbe ne bouge pas, financement compris.",
      ["Classer les lignes avant de prendre une position","Comparer directement le repo proposé par une contrepartie au « repo maximal » de la ligne"],
      ["Portage : rendement de la ligne moins coût du financement","Roll-down : gain de prix quand la ligne vieillit et descend le long de la courbe","Point mort : hausse de taux que la position supporte avant de perdre de l'argent"],
      "Suppose une courbe inchangée et un financement au même taux sur tout l'horizon. Un repo plus court que l'horizon doit être renouvelé, à un taux inconnu. Le meilleur rendement va souvent avec le plus grand risque de taux : lire le point mort."],
  en:["Compare what each line earns if the curve does not move, funding included.",
      ["Rank the lines before taking a position","Compare the repo a counterparty quotes directly with the line's \"max repo rate\""],
      ["Carry: the line's yield minus the funding cost","Roll-down: price gain as the line ages and slides down the curve","Breakeven: yield rise the position can take before losing money"],
      "Assumes an unchanged curve and the same funding rate over the whole horizon. A repo shorter than the horizon has to be rolled, at an unknown rate. The highest return often comes with the most rate risk: read the breakeven."]},
 liq:{
  fr:["Suivre la liquidité à très court terme, qui pèse sur le début de la courbe.",
      ["Voir chaque jour combien le Trésor prête aux banques, et à quel taux","Comparer ces taux au MONIA et au taux directeur"],
      ["Montant placé : trésorerie que le Trésor met à disposition des banques ce jour-là","En pension : prêt garanti par des titres. En blanc : sans garantie"],
      "Vue partielle : les opérations de Bank Al-Maghrib, principale source de liquidité, ne sont pas encore intégrées. Les montants du Trésor seuls ne mesurent pas le déficit de liquidité."],
  en:["Follow very short-term liquidity, which weighs on the front end of the curve.",
      ["See every day how much the Treasury lends to banks, and at what rate","Compare those rates with MONIA and the policy rate"],
      ["Amount placed: cash the Treasury makes available to banks that day","Repo: loan secured by securities. Unsecured: no collateral"],
      "Partial view: Bank Al-Maghrib's operations, the main source of liquidity, are not integrated yet. Treasury amounts alone do not measure the liquidity deficit."]},
 pricer:{
  fr:["Calculer le prix d'un titre à taux fixe selon les formules officielles de l'AMMC.",
      ["Vérifier un prix avant ou après une opération","Mesurer l'effet d'un mouvement de taux sur le prix","Valoriser un titre privé avec une prime de risque"],
      ["Saisir les caractéristiques du titre : le taux d'actualisation vient de la courbe BAM ou se saisit à la main","La formule appliquée est affichée avec l'échéancier actualisé","Sensibilité : variation du prix, en %, pour 1 point de taux"],
      "Titres à taux fixe, remboursés à l'échéance, à coupons annuels uniquement. Outil de contrôle, pas une valorisation officielle."],
  en:["Price a fixed-rate security with the AMMC's official formulas.",
      ["Check a price before or after a trade","Measure the effect of a rate move on the price","Value a private issuer's security with a risk premium"],
      ["Enter the security's terms: the discount rate comes from the BAM curve or is typed in","The formula applied is shown with the discounted cash flows","Sensitivity: price change, in %, for a 1-point move in yield"],
      "Fixed-rate bullet securities with annual coupons only. A checking tool, not an official valuation."]}
};
function dkIntro(k){
  const fr=LANG!=="en", d=DK_INTRO[k]; if(!d) return "";
  const [goal,uses,read]=d[fr?"fr":"en"], ul=x=>`<ul>${x.map(i=>`<li>${i}</li>`).join("")}</ul>`;
  return `<section class="dk-intro"><p class="dk-goal">${goal}</p><div class="dk-intro-g">
    <div><div class="dk-intro-l">${fr?"Utilité pour le desk":"Use for the desk"}</div>${ul(uses)}</div>
    <div><div class="dk-intro-l">${fr?"Comment le lire":"How to read it"}</div>${ul(read)}</div></div>
    <a class="dk-intro-more" href="#" onclick="selectLimits();return false;">${fr?"Limites et questions ouvertes":"Limits and open questions"} \u2192</a></section>`;
}

/* ---------- page Limites et questions ouvertes ---------- */
function renderLimits(){
  const fr=LANG!=="en";
  const Q = fr ? [
    ["Convention du TMP de la DTFE","Sur les lignes émises avec un premier coupon long, le TMP officiel s'écarte de 5 à 29 pb du taux recalculé avec les formules AMMC. Aucune variante testée ne le reproduit.","La formule ou la convention utilisée par le Trésor pour ces lignes."],
    ["Taux et durée du repo","Le taux de repo varie selon la contrepartie, et sa durée peut différer de l'horizon de détention. L'outil affiche un repo maximal par ligne et suppose un taux constant.","Les fourchettes de taux et les durées pratiquées, et si les positions sont refinancées en roulant des repos courts."],
    ["Offre du Trésor","Le besoin mensuel annoncé et le montant levé ne coïncident pas toujours, que l'on compte par date de séance ou de règlement.","La manière dont le desk rapproche l'annonce des montants levés, et s'il calcule un reste à lever."],
    ["Opérations de Bank Al-Maghrib","Avances à 7 jours, pensions et prêts garantis manquent à l'onglet Liquidité : l'API officielle renvoie une réponse vide pour ce service.","Une source exploitable, ou un contact pour l'accès à l'API."],
    ["Dates d'émission des anciennes lignes","Sans date d'émission officielle, le taux de certaines lignes adjugées depuis 2023 n'est pas recalculé (affiché « n.d. »).","Un référentiel des lignes (code ISIN, date d'émission, premier coupon)."],
    ["Prix de marché réels","Les taux utilisés sont des références (BAM) et des cotations de clôture (E-Bond), pas des prix auxquels le desk a traité.","Savoir si un accès aux données Bloomberg est possible pour contrôler les chiffres, et dans quel cadre de licence."],
    ["Collecte des données","Le site de BAM refuse les serveurs de GitHub, l'API de la courbe est figée depuis février 2025 et il n'existe pas d'API MONIA. La courbe et le MONIA dépendent d'un Mac allumé.","Une machine ou un accès fourni par la banque, si l'outil doit être utilisé au quotidien."],
    ["Mise en ligne publique","Le site et son code sont publics et portent le nom et le logo BMCE Capital.","Une confirmation que cela ne pose pas de problème, ou les conditions à respecter."],
    ["Données du modèle de prévision","Certaines rubriques du dispositif de BAM n'ont pas de série (anticipations d'inflation, conditions d'octroi du crédit), et les mouvements de taux directeur sont trop peu nombreux pour une estimation solide.","L'accès à ces séries, et un avis sur la méthode."]
  ] : [
    ["The DTFE's TMP convention","On lines issued with a long first coupon, the official TMP differs by 5 to 29 bp from the yield recomputed with the AMMC formulas. No tested variant reproduces it.","The formula or convention the Treasury uses for these lines."],
    ["Repo rate and term","The repo rate varies by counterparty, and its term may differ from the holding horizon. The tool shows a max repo rate per line and assumes a constant rate.","The rate ranges and terms used, and whether positions are funded by rolling short repos."],
    ["Treasury supply","The announced monthly need and the amount raised do not always match, whether counted by session or settlement date.","How the desk reconciles the announcement with amounts raised, and whether it computes an amount left to raise."],
    ["Bank Al-Maghrib operations","7-day advances, repos and secured loans are missing from the Liquidity tab: the official API returns an empty answer for that service.","A usable source, or a contact for API access."],
    ["Issue dates of older lines","Without an official issue date, the yield of some lines auctioned since 2023 is not recomputed (shown as \"n/a\").","A reference list of lines (ISIN, issue date, first coupon)."],
    ["Real market prices","The yields used are references (BAM) and closing quotes (E-Bond), not prices the desk traded at.","Whether Bloomberg data access is possible to check the figures, and under which licence terms."],
    ["Data collection","BAM's website refuses GitHub's servers, the curve API has been frozen since February 2025 and there is no MONIA API. The curve and MONIA depend on a Mac being on.","A machine or access provided by the bank, if the tool is to be used daily."],
    ["Public hosting","The site and its code are public and carry the BMCE Capital name and logo.","Confirmation that this is not a problem, or the conditions to respect."],
    ["Forecast model data","Some items of BAM's framework have no series (inflation expectations, credit conditions), and there are too few policy rate moves for a solid estimate.","Access to those series, and a view on the method."]
  ];
  const names = fr ? {note:"Note du matin",auctions:"Adjudications",curve:"Courbe, rich/cheap et E-Bond",carry:"Portage et roll-down",liq:"Liquidité",pricer:"Pricer obligataire"}
                   : {note:"Morning note",auctions:"Auctions",curve:"Curve, rich/cheap and E-Bond",carry:"Carry and roll-down",liq:"Liquidity",pricer:"Bond pricer"};
  const lim=Object.keys(names).map(k=>`<div class="lq-lim"><b>${names[k]}</b><p>${DK_INTRO[k][fr?"fr":"en"][3]}</p></div>`).join("");
  const cards=Q.map((q,i)=>`<section class="mt-card"><div class="mt-hd"><span class="land-num">${String(i+1).padStart(2,"0")}</span><h3>${q[0]}</h3></div><div class="mt-grid"><div><div class="mt-lab">${fr?"Constat":"What happens"}</div><p class="mt-up">${q[1]}</p></div><div><div class="mt-lab">${fr?"Ce qu'il me faut":"What I need"}</div><p class="mt-up">${q[2]}</p></div></div></section>`).join("");
  document.getElementById("limits").innerHTML=pageShell(
    fr?"Limites et questions ouvertes":"Limits and open questions",
    fr?"Là où j'ai besoin de précisions ou d'aide":"Where I need clarification or help",
    fr?"Les problèmes qui restent à régler, avec ce qu'il me faudrait pour avancer, puis les limites de chaque outil.":"The problems still to solve, with what I would need to move forward, then the limits of each tool.",
    `<div class="mt-list">${cards}</div><section class="pr-sec lq-sec"><h3>${fr?"Limites de chaque outil":"Limits of each tool"}</h3>${lim}</section>`);
}
function selectLimits(){ state.view="limits"; syncNav(); clearHead(); renderLimits(); showView("limits"); }
