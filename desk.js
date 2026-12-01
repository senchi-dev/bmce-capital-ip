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
      <p class="dk-p">${fr?`Écart au taux directeur de ${dkPctNum(pol,2)} (dernière valeur de l'historique des décisions de BAM). Volume au jour le jour en MDH.`:`Spread to the ${dkPctNum(pol,2)} policy rate (latest value in BAM's decision history). Overnight volume in MAD millions.`}</p>
      ${dkTbl([fr?"Date de référence":"Reference date","MONIA",fr?"vs taux directeur":"vs policy rate",fr?"Volume (MDH)":"Volume (MADm)",fr?"Publié le":"Published"],mRows,"dk-num")}</section>
    ${D.global.length?`<section class="pr-sec"><h3>International</h3>
      <p class="dk-p">${fr?"Dernière observation disponible sur FRED et variation vs l'observation précédente (chaque série a sa propre date).":"Latest observation available on FRED and change vs the previous one (each series has its own date)."}</p>
      ${dkTbl([fr?"Série":"Series",fr?"Niveau":"Level",fr?"Variation":"Change","Date",fr?"Précédente":"Previous"],gRows,"dk-num")}</section>`:""}
    <section class="pr-sec"><h3>${fr?"Sources et règles":"Sources and rules"}</h3><ul>${(fr?[
      "Courbe : taux de référence des bons du Trésor publiés par Bank Al-Maghrib (marché secondaire), un tableau par jour ouvré.",
      "Variations en points de base calculées sur des taux arrondis à 3 décimales, comme publiés : une variation de 0,1 pb peut venir de l'arrondi de l'interpolation.",
      "Direction de la courbe : « quasi inchangée » si aucune maturité ne bouge d'au moins 1 pb, « légère » hausse ou baisse sous 3 pb, « contrastés » si des maturités bougent en sens opposés de plus de 0,5 pb.",
      "MONIA : page Indice MONIA de BAM (10 dernières séances publiées). Taux directeur : dernière décision du Conseil de BAM. Date du prochain Conseil : calendrier 2026 arrêté par le Conseil le 16/12/2025.",
      "International : FRED (Federal Reserve Bank of St. Louis), séries DGS2, DGS10, ECBDFR, DEXUSEU, DCOILBRENTEU.",
      "Note générée automatiquement à partir des données, sans saisie manuelle. Pas une publication officielle de BMCE Capital."
    ]:[
      "Curve: Treasury bond reference rates published by Bank Al-Maghrib (secondary market), one table per business day.",
      "Changes in basis points are computed on rates rounded to 3 decimals, as published: a 0.1 bp change can come from interpolation rounding.",
      "Curve direction: \"broadly unchanged\" if no tenor moves by 1 bp or more, \"slightly\" higher or lower under 3 bp, \"mixed\" if tenors move in opposite directions by more than 0.5 bp.",
      "MONIA: BAM's MONIA index page (last 10 published sessions). Policy rate: latest decision of BAM's Council. Next Council date: 2026 calendar set by the Council on 16/12/2025.",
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
    const anom = (r.z!=null && Math.abs(r.z)>=2) ? ` <span class="dk-tag">${fr?"anomalie":"anomaly"}</span>` : "";
    return `<tr><td><b>${dkEch(r.echeance)}</b></td><td>${prNum(r.years,2)}</td><td>${dkPctNum(r.bam)}</td><td>${r.m<=365?(fr?"monétaire":"money-market"):(fr?"actuariel":"actuarial")}</td><td>${dkPctNum(r.act)}</td><td>${dkPctNum(r.fit)}</td>`
      +`<td><b>${dkBp(r.resid_bp)}</b></td><td>${r.mean_bp==null?"n.d.":dkBp(r.mean_bp)}</td><td>${r.z==null?(fr?`n.d. (${r.n_obs} obs.)`:`n/a (${r.n_obs} obs.)`):prNum(r.z,2).replace("-",DK_MINUS)+` <span class="dk-sub">(${r.n_obs})</span>`}</td><td>${read}${anom}</td></tr>`; });
  const head=[fr?"Échéance":"Maturity",fr?"Années":"Years",fr?"Taux BAM":"BAM rate",fr?"Nature":"Type",fr?"Actuariel équiv.":"Actuarial equiv.",fr?"Ajusté NS":"NS fitted",fr?"Écart":"Residual",fr?"Écart moyen":"Mean residual","z-score",fr?"Lecture":"Reading"];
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
      "z-score = (écart du jour − écart moyen de la ligne) / écart-type de ses écarts, sur toutes les séances où la ligne figure dans la courbe BAM (minimum 20). Il dit si l'écart du jour est inhabituel pour cette ligne ; « anomalie » si |z| ≥ 2.",
      "Vérifications automatiques : paramètres retrouvés exactement sur une courbe synthétique, et une ligne choquée de +10 pb ressort bien comme la plus cheap."
    ]:[
      "Data: Treasury bond reference rates published by BAM. These are reference rates, not executable prices: a residual flags a line that is out of line with the rest of the curve, not a guaranteed opportunity.",
      "Every point is converted to a 365-day actuarial rate (points up to 1 year, money-market on a 360-day basis, are converted through the equivalence (1 + r<sub>m</sub>·m/360) = (1 + r<sub>a</sub>)<sup>m/365</sup>, as in the pricer).",
      "Nelson-Siegel fit: y(t) = β0 + β1·(1 − e<sup>−t/τ</sup>)/(t/τ) + β2·[(1 − e<sup>−t/τ</sup>)/(t/τ) − e<sup>−t/τ</sup>]. τ is searched on a grid of 600 values between 0.1 and 10 years, the βs by ordinary least squares for each τ; the combination with the lowest sum of squared residuals is kept.",
      "τ is capped at 10 years: over the history the fit is as good as with 30 years (mean RMSE 4.98 vs 4.91 bp), but the long-run level β0 stays sensible (between 4.4% and 5.2%) instead of ranging from −7% to +5%.",
      "Residual (bp) = observed yield − fitted yield. Positive: the line yields more than the curve, it is cheap. Negative: it is rich. Under 1 bp in absolute value the residual is too small to interpret: the line reads \"on the curve\".",
      "z-score = (today's residual − the line's mean residual) / standard deviation of its residuals, over every session where the line appears in BAM's curve (minimum 20). It says whether today's residual is unusual for that line; \"anomaly\" if |z| ≥ 2.",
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
      +`<td>${r.cover==null?"n.d.":prNum(r.cover,2)+"x"}</td><td>${r.quote==="price"?(fr?"prix":"price"):(fr?"taux":"rate")}</td><td>${pub}</td><td>${lim}</td>`
      +`<td><b>${r.y_wavg==null?"n.d.":prPct(r.y_wavg)}</b></td><td>${r.tail_bp==null?"n.d.":dkBp(r.tail_bp)}</td><td>${r.curve==null?"n.d.":prPct(r.curve)}</td><td><b>${dkBp(r.spread_bp)}</b></td></tr>`; });
  const head=[fr?"Maturité":"Tenor",fr?"Ligne":"Line",fr?"Soumis (MDH)":"Bids (MADm)",fr?"Retenu (MDH)":"Allotted (MADm)",fr?"Couverture":"Cover",fr?"Cotation":"Quoted in",fr?"Moyen pondéré publié":"Published average",fr?"Limite publiée":"Published limit",fr?"Taux moyen":"Average yield",fr?"Queue":"Tail",`${fr?"Courbe BAM":"BAM curve"}<br><span class="dk-sub">${dkDate(a.curve_date)}</span>`,fr?"Écart vs courbe":"vs curve"];
  const hRows=L.map(x=>{ const served=x.rows.filter(r=>r.allotted).map(r=>dkAucTenor(r.tenor)).join(", ")||(fr?"aucune":"none");
    return `<tr class="${x===a?"on":""}"><td>${dkDate(x.settle)}</td><td>${prNum(x.bids,0)}</td><td>${prNum(x.allotted,0)}</td><td>${x.served==null?"n.d.":prNum(x.served*100,1)+DK_NB+"%"}</td><td>${served}</td></tr>`; });
  return `
    <div class="dk-pick"><label for="dk-settle">${fr?"Date de règlement":"Settlement date"}</label><select id="dk-settle">${opts}</select></div>
    <div class="dk-kpis">${kpi(fr?"Soumis":"Bids", prNum(a.bids,0)+DK_NB+(fr?"MDH":"MADm"))}${kpi(fr?"Levé":"Raised", prNum(a.allotted,0)+DK_NB+(fr?"MDH":"MADm"))}${kpi(fr?"Taux de satisfaction":"Served", a.served==null?"n.d.":prNum(a.served*100,1)+DK_NB+"%")}${kpi(fr?"Couverture globale":"Overall cover", a.allotted?prNum(a.bids/a.allotted,2)+"x":"n.d.")}</div>
    <section class="pr-sec"><h3>${fr?"Résultats par ligne":"Results by line"}</h3>
      <p class="dk-p">${a.src==="api"?(fr?"Source : API officielle de BAM (la page publique de BAM n'était pas joignable ; ces chiffres seront remplacés par ceux de la page au prochain rafraîchissement et tout écart sera signalé).":"Source: BAM's official API (BAM's public page was unreachable; these figures will be replaced by the page's at the next refresh and any difference will be flagged)."):(fr?"Source : page « Résultats des émissions de bons du Trésor » de BAM.":"Source: BAM's \"Treasury bond issuance results\" page.")}</p>
      ${dkTbl(head,rows,"dk-num")}</section>
    <section class="pr-sec"><h3>${fr?`Historique (${L.length} adjudications)`:`History (${L.length} auctions)`}</h3>${dkHistSvg()}
      ${dkTbl([fr?"Règlement":"Settlement",fr?"Soumis (MDH)":"Bids (MADm)",fr?"Levé (MDH)":"Raised (MADm)",fr?"Satisfaction":"Served",fr?"Maturités servies":"Tenors served"],hRows,"dk-num")}</section>
    <section class="pr-sec"><h3>${fr?"Méthode":"Method"}</h3><ul>${(fr?[
      "Source : résultats des émissions de bons du Trésor publiés par BAM, par date de règlement. Montants en millions de dirhams.",
      "Couverture = soumis / retenu ; taux de satisfaction = retenu / soumis. Queue = taux limite − taux moyen pondéré (en pb) : plus elle est grande, plus le Trésor a dû aller chercher des offres chères pour servir le montant.",
      "Lignes à 13 et 26 semaines : BAM publie un taux, repris tel quel (taux monétaire). Autres lignes : BAM publie un prix pied de coupon. Le taux est obtenu en ajoutant le coupon couru puis en résolvant la formule de l'annexe II.2.N de la circulaire AMMC qui correspond à la ligne : (1) maturité initiale ≤ 1 an ; (2) ou (3) maturité résiduelle ≤ 1 an ; (4.1) ligne normale ; (4.2) et (4.3) ligne à premier coupon long. Ce sont les formules du pricer du site, vérifiées à l'identique.",
      "Calendrier des coupons : premier coupon au premier anniversaire de l'échéance situé au moins un an après l'émission (premier coupon long sinon), puis chaque année. Coupon couru = coupon × jours depuis l'émission ou le coupon précédent / A, avec A = 366 si la période de coupon en cours contient un 29 février, 365 sinon. Cette règle reproduit au centime les 50 coupons courus publiés par le Trésor dans 20 communiqués d'émission (juin à novembre 2026) ; un premier coupon court, ou A pris sur l'année civile, ne les reproduit pas.",
      "Dates d'émission : celles des communiqués d'émission du Trésor (ligne citée avec son code ISIN). Une ligne absente de ces communiqués n'est calculée que si elle était déjà servie deux ans avant le règlement : son premier coupon est alors forcément passé et son calendrier est standard. Sinon le taux n'est pas calculé (n.d.) plutôt qu'estimé.",
      "Contrôle : la ligne 11/10/2032 (émise le 19/10/2026, premier coupon long, formule 4.3, A = 366) adjugée au prix moyen de 97,93 % le 16/11/2026 ressort à 3,275 %, et BAM publie cette ligne à 3,280 % dans sa courbe de référence du 27/11/2026.",
      "Écart vs courbe = taux moyen − taux de la courbe de référence BAM du dernier jour ouvré avant le règlement, interpolé à la maturité résiduelle de la ligne avec les règles du pricer.",
      "Vérifications automatiques à chaque mise à jour : les 50 coupons courus du Trésor reproduits au centime, sommes des lignes égales au total publié par BAM, queue ≥ 0, couverture ≥ 1, et chaque prix recalculé au taux obtenu par le pricer du site redonne le prix publié plus le coupon couru (écart < 10<sup>−8</sup>), avec la même formule et le même A."
    ]:[
      "Source: Treasury bond issuance results published by BAM, by settlement date. Amounts in MAD millions.",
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
function renderDesk(){
  const fr=dkFr(), el=document.getElementById("desk");
  if(typeof DESK==="undefined" || !DESK){ el.innerHTML=pageShell(fr?"Outil":"Tool", fr?"Desk taux MAD":"MAD rates desk", "", `<p>${fr?"Données indisponibles.":"Data unavailable."}</p>`); return; }
  const tabs=[["note",fr?"Note du matin":"Morning note"],["curve",fr?"Courbe & rich/cheap":"Curve & rich/cheap"],["auctions",fr?"Adjudications":"Auctions"]];
  const body = DKS.tab==="curve" ? dkCurveTab() : (DKS.tab==="auctions" ? dkAuctionTab() : dkNoteTab());
  el.innerHTML=pageShell(fr?"Outil":"Tool", fr?"Desk taux MAD":"MAD rates desk",
    fr?`Trois outils de desk taux, recalculés chaque matin à partir des publications de Bank Al-Maghrib : la note du matin, la courbe et l'analyse rich/cheap, les adjudications du Trésor. Courbe BAM au ${dkDate(DESK.asof)}, page générée le ${dkDate(DESK.built)}.`
      :`Three rates desk tools, recomputed every morning from Bank Al-Maghrib's publications: the morning note, the curve with rich/cheap analysis, and Treasury auctions. BAM curve as of ${dkDate(DESK.asof)}, page generated on ${dkDate(DESK.built)}.`,
    `<div class="seg dk-tabs" id="dk-tabs">${tabs.map(([k,l])=>`<button type="button" data-k="${k}" class="${k===DKS.tab?"on":""}">${l}</button>`).join("")}</div><div id="dk-body">${body}</div>`);
  document.getElementById("dk-tabs").addEventListener("click",e=>{ const b=e.target.closest("button[data-k]"); if(!b) return; DKS.tab=b.dataset.k; renderDesk(); });
  const c=document.getElementById("dk-copy"); if(c) c.addEventListener("click",dkCopy);
  const s=document.getElementById("dk-settle"); if(s) s.addEventListener("change",()=>{ DKS.settle=s.value; renderDesk(); });
}
