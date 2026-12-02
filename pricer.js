/* ---------- Pricer obligataire : circulaire du CDVM (AMMC), annexes Livre II, annexe II.2.N ---------- */
const PR_DAY = 86400000;
const PRS = { issuer:"etat", src:"curve", vals:null };

function prParseISO(s){ if(!s) return NaN; const [y,m,d]=s.split("-").map(Number); return Date.UTC(y,m-1,d); }
function prParseFR(s){ const [d,m,y]=s.split("/").map(Number); return Date.UTC(y,m-1,d); }
function prISO(t){ return new Date(t).toISOString().slice(0,10); }
function prDays(a,b){ return Math.round((b-a)/PR_DAY); }
function prAddYears(t,k){ const d=new Date(t), y=d.getUTCFullYear()+k, m=d.getUTCMonth(), last=new Date(Date.UTC(y,m+1,0)).getUTCDate(); return Date.UTC(y,m,Math.min(d.getUTCDate(),last)); }
function prLeap(y){ return (y%4===0 && y%100!==0) || y%400===0; }
/* Un 29 fevrier dans [a, b[ ? (a, b en ms UTC) */
function prHas29(a,b){ for(let y=new Date(a).getUTCFullYear(); y<=new Date(b).getUTCFullYear(); y++){ if(prLeap(y)){ const f=Date.UTC(y,1,29); if(f>=a && f<b) return true; } } return false; }
function prDate(t){ return new Date(t).toLocaleDateString(locale(),{day:"2-digit",month:"2-digit",year:"numeric",timeZone:"UTC"}); }
function prNum(v,d){ return Number(v).toLocaleString(locale(),{minimumFractionDigits:d,maximumFractionDigits:d}); }
function prPct(v,d){ return prNum(v*100, d==null?3:d)+String.fromCharCode(160)+"%"; }

/* Courbe BAM : maturite de chaque ligne = echeance - date de valeur ; <= 1 an : taux monetaire, > 1 an : taux actuariel */
function prCurve(){
  const pts=(typeof CURVE!=="undefined" && CURVE && CURVE.points) ? CURVE.points : [];
  return pts.map(p=>{ const ech=prParseFR(p.echeance), dv=prParseFR(p.date_valeur); return {ech, dv, r:p.taux/100, m:prDays(dv,ech)}; })
            .filter(p=>p.m>0).sort((a,b)=>a.m-b.m);
}
const prToAct=(rm,m)=>Math.pow(1+rm*m/360,365/m)-1;   // monetaire -> actuariel (equivalence de valeur acquise)
const prToMon=(ra,m)=>(Math.pow(1+ra,m/365)-1)*360/m; // actuariel -> monetaire
function prCurveRate(m){
  const P=prCurve(); if(P.length<2) return null;
  if(m<=P[0].m) return {r:Math.round(P[0].r*1e5)/1e5, raw:P[0].r, how:"flat", a:P[0], b:null, conv:null};
  const i=P.findIndex(p=>p.m>=m);
  let a, b, how;
  if(i<0){ a=P[P.length-2]; b=P[P.length-1]; how="extra"; } else { a=P[i-1]; b=P[i]; how="inter"; }
  let ra=a.r, rb=b.r, conv=null;
  if(m<=365 && b.m>365){ rb=prToMon(b.r,b.m); conv="b2mon"; }
  else if(m>365 && a.m<=365){ ra=prToAct(a.r,a.m); conv="a2act"; }
  const raw=ra+(rb-ra)*(m-a.m)/(b.m-a.m);
  return {r:Math.round(raw*1e5)/1e5, raw, how, a, b, ra, rb, conv};
}

/* Choix de la formule de l'annexe selon maturite initiale, maturite residuelle et type de ligne */
function prAnalyze(q){
  const fr=LANG!=="en", err=[];
  if(!(q.N>0)) err.push(fr?"Le nominal doit être positif.":"Nominal must be positive.");
  if(!(q.tf>=0)) err.push(fr?"Le taux facial doit être renseigné.":"Enter the coupon rate.");
  if(!(q.em<q.mat)) err.push(fr?"La date d'échéance doit suivre la date d'émission.":"Maturity must come after the issue date.");
  if(!(q.val>=q.em)) err.push(fr?"La date d'évaluation doit être postérieure ou égale à la date d'émission.":"Valuation date must be on or after the issue date.");
  if(!(q.val<q.mat)) err.push(fr?"La date d'évaluation doit précéder l'échéance.":"Valuation date must be before maturity.");
  const c1 = (q.c1 && !isNaN(q.c1)) ? q.c1 : Math.min(prAddYears(q.em,1), q.mat);
  if(!(c1>q.em && c1<=q.mat)) err.push(fr?"La date du premier coupon doit être comprise entre l'émission et l'échéance.":"First coupon date must fall between issue and maturity.");
  if(err.length) return {err};
  const Mi=prDays(q.em,q.mat), Mr=prDays(q.val,q.mat);
  const post=c1>prAddYears(q.em,1);
  const dates=[]; let d=c1; while(d<q.mat){ dates.push(d); d=prAddYears(d,1); } dates.push(q.mat);
  const single=dates.length===1;
  const up=dates.filter(x=>x>q.val), n=up.length, nj=n?prDays(q.val,up[0]):0;
  // A (« 366 si l'annee en cours est bissextile ») : annee de la periode de coupon en cours, [coupon precedent
  // ou emission, prochain coupon[. Convention qui reproduit au centime les coupons courus publies par le Tresor.
  const nxt=n?up[0]:q.mat, prev=(nxt===dates[0])?q.em:prAddYears(nxt,-1);
  const A=prHas29(prev,nxt)?366:365;
  let f;
  if(Mi<=365) f="1";
  else if(Mr<=365) f=(post&&single)?"3":"2";
  else f=(post&&single)?"4.2":((post && q.val<c1)?"4.3":"4.1");
  return {err, A, Mi, Mr, c1, post, single, dates, up, n, nj, f};
}

function prPrice(q,an,tr){
  const {N,tf}=q, {A,Mi,Mr,nj,n,up,f}=an, fl=[];
  const add=(date,amt,disc,expo)=>fl.push({date,amt,disc,expo,pv:amt/disc});
  if(f==="1") add(q.mat, N*(1+tf*Mi/360), 1+tr*Mr/360, null);
  else if(f==="2") add(q.mat, N*(1+tf), 1+tr*Mr/360, null);
  else if(f==="3") add(q.mat, N*(1+tf*Mi/A), 1+tr*Mr/360, null);
  else if(f==="4.2") add(q.mat, N*(1+tf*Mi/A), Math.pow(1+tr,nj/A), nj/A);
  else for(let i=1;i<=n;i++){
    let c=N*tf;
    if(f==="4.3" && i===1) c=N*tf*prDays(q.em,an.c1)/A;
    if(i===n) c+=N;
    const e=nj/A+i-1; add(up[i-1], c, Math.pow(1+tr,e), e);
  }
  return {P:fl.reduce((s,x)=>s+x.pv,0), fl};
}

function prRead(){
  const g=id=>document.getElementById(id);
  return { N:parseFloat(g("pr-N").value), tf:parseFloat(g("pr-tf").value)/100,
           em:prParseISO(g("pr-em").value), mat:prParseISO(g("pr-mat").value),
           c1:g("pr-c1").value?prParseISO(g("pr-c1").value):null, val:prParseISO(g("pr-val").value),
           trm:parseFloat(g("pr-tr").value)/100, p:parseFloat(g("pr-p").value)/100 };
}
function prSnapshot(){
  const ids=["pr-N","pr-tf","pr-em","pr-mat","pr-c1","pr-val","pr-tr","pr-p"], o={};
  for(const id of ids){ const el=document.getElementById(id); if(el) o[id]=el.value; }
  PRS.vals=o;
}

const PR_FORMULA = {
  "1":  "P = N × (1 + t_f × M_i / 360) / (1 + t_r × M_r / 360)",
  "2":  "P = N × (1 + t_f) / (1 + t_r × M_r / 360)",
  "3":  "P = N × (1 + t_f × M_i / A) / (1 + t_r × M_r / 360)",
  "4.1":"P = N / (1 + t_r)^(nj/A) × [ Σ(i=1..n) t_f / (1 + t_r)^(i-1) + 1 / (1 + t_r)^(n-1) ]",
  "4.2":"P = N × (1 + t_f × M_i / A) / (1 + t_r)^(nj/A)",
  "4.3":"P = N / (1 + t_r)^(nj/A) × [ t_f × (D_1c - D_Em) / A + Σ(i=2..n) t_f / (1 + t_r)^(i-1) + 1 / (1 + t_r)^(n-1) ]"
};
function prFormulaLabel(f){
  const fr=LANG!=="en";
  return ({
    "1": fr?"Maturité initiale ≤ 1 an":"Initial maturity ≤ 1 year",
    "2": fr?"Maturité initiale > 1 an, résiduelle ≤ 1 an":"Initial maturity > 1 year, residual ≤ 1 year",
    "3": fr?"Ligne postérieure à un seul flux, résiduelle ≤ 1 an":"Single-flow long-first-coupon line, residual ≤ 1 year",
    "4.1": fr?"Ligne normale, résiduelle > 1 an":"Standard line, residual > 1 year",
    "4.2": fr?"Ligne postérieure à un seul flux, résiduelle > 1 an":"Single-flow long-first-coupon line, residual > 1 year",
    "4.3": fr?"Ligne postérieure à plusieurs flux, avant le 1er coupon":"Long-first-coupon line, several flows, before the first coupon"
  })[f];
}

function prCurveSvg(m, cr){
  const P=prCurve(); if(!P.length) return "";
  const W=680, H=250, ml=46, mr=16, mt=16, mb=34;
  const xmax=Math.max(P[P.length-1].m, m)/365, rs=P.map(p=>p.r*100).concat(cr?[cr.r*100]:[]);
  const ymin=Math.floor(Math.min(...rs)*2)/2-0.25, ymax=Math.ceil(Math.max(...rs)*2)/2+0.25;
  const X=y=>ml+(y/(xmax*1.02))*(W-ml-mr), Y=v=>H-mb-(v-ymin)/(ymax-ymin)*(H-mt-mb);
  let g="";
  for(let v=Math.ceil(ymin*2)/2; v<=ymax; v+=0.5){ g+=`<line x1="${ml}" x2="${W-mr}" y1="${Y(v)}" y2="${Y(v)}" stroke="var(--line)"/><text x="${ml-8}" y="${Y(v)+4}" text-anchor="end" font-size="11" fill="var(--muted)">${prNum(v,1)}</text>`; }
  const step=xmax>20?5:(xmax>8?2:1);
  for(let y=0; y<=xmax; y+=step){ g+=`<text x="${X(y)}" y="${H-12}" text-anchor="middle" font-size="11" fill="var(--muted)">${y}${LANG==="en"?"y":" a"}</text>`; }
  const path=P.map((p,i)=>(i?"L":"M")+X(p.m/365).toFixed(1)+" "+Y(p.r*100).toFixed(1)).join(" ");
  g+=`<path d="${path}" fill="none" stroke="var(--blue)" stroke-width="2.4" stroke-linejoin="round"/>`;
  for(const p of P){ const on=cr && (p===cr.a || p===cr.b); g+=`<circle cx="${X(p.m/365)}" cy="${Y(p.r*100)}" r="${on?5.5:4}" fill="${on?"var(--ink)":"var(--blue)"}" stroke="var(--panel)" stroke-width="2"/>`; }
  if(cr){ const x=X(m/365), y=Y(cr.r*100);
    g+=`<line x1="${x}" x2="${x}" y1="${mt}" y2="${H-mb}" stroke="var(--ink)" stroke-dasharray="3 4"/><circle cx="${x}" cy="${y}" r="7" fill="var(--hike)" stroke="var(--panel)" stroke-width="2.5"/>`;
    g+=`<text x="${Math.min(x+10,W-120)}" y="${Math.max(y-12,mt+12)}" font-size="12.5" font-weight="700" fill="var(--ink)">${prPct(cr.r)}</text>`; }
  return `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${LANG==="en"?"BAM reference curve":"Courbe de référence BAM"}">${g}</svg>`;
}

function prCalc(){
  const fr=LANG!=="en", q=prRead(), an=prAnalyze(q), $=id=>document.getElementById(id);
  prSnapshot();
  const errBox=$("pr-err");
  if(an.err && an.err.length){ errBox.hidden=false; errBox.innerHTML=an.err.join("<br>"); $("pr-res").classList.add("pr-dim"); return; }
  errBox.hidden=true; $("pr-res").classList.remove("pr-dim");
  // taux d'actualisation
  let cr=null, tA, srcTxt;
  if(PRS.src==="curve"){ cr=prCurveRate(an.Mr); }
  if(cr){ tA=cr.r; srcTxt=fr?"courbe BAM":"BAM curve"; }
  else { tA=q.trm; srcTxt=fr?"saisi":"entered"; }
  if(!(tA>-1)){ errBox.hidden=false; errBox.textContent=fr?"Renseignez un taux d'actualisation.":"Enter a discount rate."; return; }
  const p=(PRS.issuer==="prive" && q.p>=0)?q.p:0, tr=tA+p;
  const res=prPrice(q,an,tr);
  const up=prPrice(q,an,tr-0.0001).P, dn=prPrice(q,an,tr+0.0001).P, S=50/res.P*((up-dn)*100);
  const kind=an.Mr<=365?(fr?"monétaire":"money-market"):(fr?"actuariel":"actuarial");
  $("pr-price").textContent=prNum(res.P,2)+String.fromCharCode(160)+"DH";
  $("pr-pct").textContent=(fr?"soit ":"i.e. ")+prNum(res.P/q.N*100,3)+(fr?" % du nominal":"% of nominal");
  $("pr-badge").innerHTML=`<b>(${an.f})</b> ${prFormulaLabel(an.f)}`;
  const kv=[
    [fr?"Taux d'actualisation t<sub>r</sub>":"Discount rate t<sub>r</sub>", prPct(tr)+` <span class="pr-small">${kind}, ${srcTxt}${p?(fr?" + prime ":" + premium ")+prPct(p):""}</span>`],
    [fr?"Sensibilité (annexe II.2.M)":"Sensitivity (annex II.2.M)", prNum(S,3)+` <span class="pr-small">${fr?"% de variation du prix pour 1 % de taux":"% price change for a 1% rate move"}</span>`],
    [fr?"Maturité initiale M<sub>i</sub>":"Initial maturity M<sub>i</sub>", prNum(an.Mi,0)+(fr?" j":" d")],
    [fr?"Maturité résiduelle M<sub>r</sub>":"Residual maturity M<sub>r</sub>", prNum(an.Mr,0)+(fr?" j":" d")],
    [fr?"Coupons à venir n":"Coupons to come n", an.n],
    [fr?"Jours au prochain coupon n<sub>j</sub>":"Days to next coupon n<sub>j</sub>", prNum(an.nj,0)],
    ["A", an.A+(fr?" j":" d")],
    [fr?"Type de ligne":"Line type", an.post?(fr?"postérieure (1er coupon > 1 an)":"long first coupon (> 1 year)"):(fr?"normale":"standard")]
  ];
  $("pr-kv").innerHTML=kv.map(([k,v])=>`<div><dt>${k}</dt><dd>${v}</dd></div>`).join("");
  // formule
  const vals=[`N = ${prNum(q.N,2)}`, `t_f = ${prPct(q.tf)}`, `t_r = ${prPct(tr)}`];
  if(["1","3","4.2"].includes(an.f)) vals.push(`M_i = ${an.Mi}`);
  if(["1","2","3"].includes(an.f)) vals.push(`M_r = ${an.Mr}`);
  if(an.f.startsWith("4")) vals.push(`nj = ${an.nj}`, `n = ${an.n}`);
  if(["3","4.1","4.2","4.3"].includes(an.f)) vals.push(`A = ${an.A}`);
  if(an.f==="4.3") vals.push(`D_1c - D_Em = ${prDays(q.em,an.c1)}`);
  $("pr-formula").innerHTML=`<div class="th-eq">${PR_FORMULA[an.f]}</div><div class="th-eq pr-vals">${vals.join("    ")}</div>`;
  // courbe
  const curveBox=$("pr-curve");
  if(PRS.src==="curve" && cr){
    const P=prCurve(), fmtR=r=>prPct(r);
    let how;
    if(cr.how==="flat") how=fr?`La maturité résiduelle (${an.Mr} j) est inférieure au premier point de la courbe (${cr.a.m} j) : la courbe est plate entre 0 et ce point, le taux retenu est celui du premier point.`:`The residual maturity (${an.Mr} d) is shorter than the first curve point (${cr.a.m} d): the curve is flat from 0 to that point, so its rate is used.`;
    else {
      const conv = cr.conv==="b2mon" ? (fr?` Le point long (${cr.b.m} j) est actuariel et la maturité recherchée est ≤ 1 an : il est converti en taux monétaire (${fmtR(cr.rb)}).`:` The longer point (${cr.b.m} d) is actuarial and the target maturity is ≤ 1 year: it is converted to a money-market rate (${fmtR(cr.rb)}).`)
                 : cr.conv==="a2act" ? (fr?` Le point court (${cr.a.m} j) est monétaire et la maturité recherchée est > 1 an : il est converti en taux actuariel (${fmtR(cr.ra)}).`:` The shorter point (${cr.a.m} d) is a money-market rate and the target maturity is > 1 year: it is converted to an actuarial rate (${fmtR(cr.ra)}).`) : "";
      how=(cr.how==="inter"
        ? (fr?`Maturité résiduelle de ${prNum(an.Mr,0)} j, encadrée par ${prNum(cr.a.m,0)} j (${fmtR(cr.a.r)}) et ${prNum(cr.b.m,0)} j (${fmtR(cr.b.r)}) : interpolation linéaire.`:`Residual maturity of ${prNum(an.Mr,0)} d, between ${prNum(cr.a.m,0)} d (${fmtR(cr.a.r)}) and ${prNum(cr.b.m,0)} d (${fmtR(cr.b.r)}): linear interpolation.`)
        : (fr?`Maturité résiduelle de ${prNum(an.Mr,0)} j, au-delà du dernier point : extrapolation linéaire à partir des deux derniers points.`:`Residual maturity of ${prNum(an.Mr,0)} d, beyond the last point: linear extrapolation from the last two points.`))
        + conv + (fr?` Résultat ${prPct(cr.raw,5)}, arrondi à 3 décimales : <b>${fmtR(cr.r)}</b>.`:` Result ${prPct(cr.raw,5)}, rounded to 3 decimals: <b>${fmtR(cr.r)}</b>.`);
    }
    const rows=P.map(p=>`<tr class="${(p===cr.a||p===cr.b)?"on":""}"><td>${prDate(p.ech)}</td><td>${prDate(p.dv)}</td><td>${prNum(p.m,0)}</td><td>${prPct(p.r)}</td><td>${p.m<=365?(fr?"monétaire":"money-market"):(fr?"actuariel":"actuarial")}</td></tr>`).join("");
    curveBox.innerHTML=`<div class="pr-curve">${prCurveSvg(an.Mr,cr)}</div><p>${how}</p>
      <div class="th-tbl"><table><thead><tr><th>${fr?"Échéance":"Maturity"}</th><th>${fr?"Date de valeur":"Value date"}</th><th>${fr?"Maturité (j)":"Maturity (d)"}</th><th>${fr?"Taux":"Rate"}</th><th>${fr?"Nature":"Type"}</th></tr></thead><tbody>${rows}</tbody></table></div>`;
  } else {
    curveBox.innerHTML=`<p>${fr?"Taux saisi manuellement : la courbe n'est pas utilisée.":"Rate entered manually: the curve is not used."}</p>`;
  }
  // echeancier
  const mm=["1","2","3"].includes(an.f);
  $("pr-flows").innerHTML=`<div class="th-tbl"><table><thead><tr><th>#</th><th>Date</th><th>${fr?"Flux (DH)":"Cash flow (MAD)"}</th><th>${mm?(fr?"Facteur 1 + t<sub>r</sub>·M<sub>r</sub>/360":"Factor 1 + t<sub>r</sub>·M<sub>r</sub>/360"):(fr?"Exposant":"Exponent")}</th><th>${fr?"Valeur actuelle (DH)":"Present value (MAD)"}</th></tr></thead><tbody>`
    + res.fl.map((x,i)=>`<tr><td>${i+1}</td><td>${prDate(x.date)}</td><td>${prNum(x.amt,2)}</td><td>${mm?prNum(x.disc,6):prNum(x.expo,6)}</td><td>${prNum(x.pv,2)}</td></tr>`).join("")
    + `<tr class="pr-tot"><td></td><td>${fr?"Total = P":"Total = P"}</td><td></td><td></td><td>${prNum(res.P,2)}</td></tr></tbody></table></div>`;
}

function renderPricer(){
  const fr=LANG!=="en", el=document.getElementById("pricer");
  if(el.dataset.ready) prSnapshot();
  const cdate=(typeof CURVE!=="undefined" && CURVE && CURVE.date) ? CURVE.date : prISO(Date.now());
  const v=Object.assign({"pr-N":"100000","pr-tf":"3.40","pr-em":"2024-04-15","pr-mat":"2034-04-15","pr-c1":"","pr-val":cdate,"pr-tr":"3.000","pr-p":"0.50"}, PRS.vals||{});
  const seg=(id,opts,cur)=>`<div class="seg" id="${id}">`+opts.map(([k,l])=>`<button type="button" data-k="${k}" class="${k===cur?"on":""}">${l}</button>`).join("")+`</div>`;
  const fld=(id,lab,type,help,extra)=>`<div class="pr-f ${extra||""}"><label for="${id}">${lab}</label><input id="${id}" type="${type}" ${type==="number"?'step="any"':""} value="${v[id]}">${help?`<small>${help}</small>`:""}</div>`;
  const curveInfo = (typeof CURVE!=="undefined" && CURVE && CURVE.points && CURVE.points.length)
    ? (fr?`Courbe de référence des bons du Trésor publiée par BAM le ${prDate(prParseISO(CURVE.date))}, ${CURVE.points.length} points.`:`BAM Treasury reference curve published on ${prDate(prParseISO(CURVE.date))}, ${CURVE.points.length} points.`)
    : (fr?"Courbe BAM indisponible : saisissez le taux.":"BAM curve unavailable: enter the rate.");
  const body=`
    <div class="pr-grid">
      <form class="pr-form" id="pr-form" onsubmit="return false">
        <div class="pr-f full"><label>${fr?"Émetteur":"Issuer"}</label>${seg("pr-issuer",[["etat",fr?"État (bons du Trésor)":"State (Treasury bonds)"],["prive",fr?"Privé":"Private"]],PRS.issuer)}</div>
        ${fld("pr-N",fr?"Nominal N (DH)":"Nominal N (MAD)","number")}
        ${fld("pr-tf",fr?"Taux facial t<sub>f</sub> (%)":"Coupon rate t<sub>f</sub> (%)","number")}
        ${fld("pr-em",fr?"Date d'émission":"Issue date","date")}
        ${fld("pr-mat",fr?"Date d'échéance":"Maturity date","date")}
        ${fld("pr-c1",fr?"Date du 1<sup>er</sup> coupon":"First coupon date","date",fr?"Vide = un an après l'émission (ligne normale). Au-delà d'un an : ligne postérieure.":"Empty = one year after issue (standard line). Later than one year: long first coupon.")}
        ${fld("pr-val",fr?"Date d'évaluation":"Valuation date","date")}
        <div class="pr-f full"><label>${fr?"Taux d'actualisation":"Discount rate"}</label>${seg("pr-src",[["curve",fr?"Courbe BAM":"BAM curve"],["manual",fr?"Saisie manuelle":"Manual"]],PRS.src)}<small>${curveInfo}</small></div>
        ${fld("pr-tr",fr?"Taux de rendement t<sub>r</sub> (%)":"Yield t<sub>r</sub> (%)","number",fr?"Monétaire si M<sub>r</sub> ≤ 1 an, actuariel sinon.":"Money-market if M<sub>r</sub> ≤ 1 year, actuarial otherwise.","pr-man")}
        ${fld("pr-p",fr?"Prime de risque p (%)":"Risk premium p (%)","number",fr?"Ajoutée au taux des bons du Trésor (article II.2.35 de la circulaire).":"Added to the Treasury rate (article II.2.35 of the circular).","pr-prime")}
      </form>
      <div class="pr-out" id="pr-res">
        <div class="pr-lab">${fr?"Prix du titre P":"Price of the security P"}</div>
        <div class="pr-price" id="pr-price"></div>
        <div class="pr-pct" id="pr-pct"></div>
        <div class="pr-badge" id="pr-badge"></div>
        <dl class="pr-kv" id="pr-kv"></dl>
        <div class="pr-err" id="pr-err" hidden></div>
      </div>
    </div>
    <section class="pr-sec"><h3>${fr?"Formule appliquée":"Formula applied"}</h3><div id="pr-formula"></div></section>
    <section class="pr-sec"><h3>${fr?"Taux d'actualisation":"Discount rate"}</h3><div id="pr-curve"></div></section>
    <section class="pr-sec"><h3>${fr?"Échéancier actualisé":"Discounted cash flows"}</h3><div id="pr-flows"></div></section>
    <section class="pr-sec"><h3>${fr?"Méthode":"Method"}</h3>
      <ul>${(fr?[
        "Titres de créance à taux fixe, remboursables in fine, à coupons annuels (annexe II.2.N, parties III-A et III-B). Le prix calculé est le prix du titre tel que défini par l'annexe.",
        "Choix de la formule : maturité initiale ≤ 1 an (1) ; maturité initiale > 1 an et résiduelle ≤ 1 an (2), ou (3) pour une ligne postérieure à un seul flux ; résiduelle > 1 an : ligne normale (4.1), ligne postérieure à un seul flux (4.2), ligne postérieure à plusieurs flux évaluée avant son premier coupon (4.3).",
        "Taux d'actualisation tiré de la courbe BAM : interpolation linéaire entre les deux maturités qui encadrent, extrapolation linéaire au-delà du dernier point, courbe plate entre 0 et le premier point (8 à 13 semaines), arrondi à 3 décimales, conversion monétaire/actuariel quand l'interpolation franchit un an.",
        "Titres privés : le taux des bons du Trésor est augmenté de la prime de risque p, définie par l'article II.2.35 de la circulaire et à saisir ici.",
        "Sensibilité : S = 50 / P(t) × ( P(t − 0,01) − P(t + 0,01) ), annexe II.2.M.",
        "Points que l'annexe ne précise pas et qui sont des choix d'implémentation : conversion entre taux par l'équivalence (1 + t<sub>m</sub>·m/360) = (1 + t<sub>a</sub>)<sup>m/365</sup> ; A (« 366 si l'année en cours est bissextile ») lu comme la période de coupon en cours : 366 si elle contient un 29 février, 365 sinon, la lecture qui reproduit au centime les 50 coupons courus publiés par le Trésor dans ses communiqués d'émission de juin à novembre 2026 (la lecture « année civile de la date d'évaluation » en manque 8) ; maturité de chaque point de courbe = échéance moins date de valeur publiée par BAM.",
        "Hors champ : titres amortissables (courbe zéro coupon), taux révisables, coupons non annuels.",
        "Source : circulaire du CDVM (AMMC), annexes du Livre II, version d'octobre 2014, annexe II.2.N (pp. 85 à 89) et annexe II.2.M (p. 84). Outil pédagogique, pas une valorisation officielle."
      ]:[
        "Fixed-rate bullet debt securities with annual coupons (annex II.2.N, parts III-A and III-B). The computed price is the price of the security as the annex defines it.",
        "Formula choice: initial maturity ≤ 1 year (1); initial maturity > 1 year and residual ≤ 1 year (2), or (3) for a single-flow long-first-coupon line; residual > 1 year: standard line (4.1), single-flow long-first-coupon line (4.2), long-first-coupon line with several flows valued before its first coupon (4.3).",
        "Discount rate from the BAM curve: linear interpolation between the two bracketing maturities, linear extrapolation beyond the last point, flat curve between 0 and the first point (8 to 13 weeks), rounded to 3 decimals, money-market/actuarial conversion when the interpolation crosses one year.",
        "Private issuers: the Treasury rate is increased by the risk premium p, defined in article II.2.35 of the circular and entered here.",
        "Sensitivity: S = 50 / P(t) × ( P(t − 0.01) − P(t + 0.01) ), annex II.2.M.",
        "Points the annex leaves open, handled as implementation choices: rate conversion through the equivalence (1 + t<sub>m</sub>·m/360) = (1 + t<sub>a</sub>)<sup>m/365</sup>; A (\"366 if the current year is a leap year\") read as the current coupon period: 366 if it contains a 29 February, 365 otherwise, the reading that reproduces to the centime the 50 accrued coupons published by the Treasury in its issuance notices from June to November 2026 (reading it as the calendar year of the valuation date misses 8); maturity of each curve point = maturity date minus the value date published by BAM.",
        "Out of scope: amortising securities (zero-coupon curve), floating rates, non-annual coupons.",
        "Source: CDVM (AMMC) circular, Book II annexes, October 2014 version, annex II.2.N (pp. 85 to 89) and annex II.2.M (p. 84). Teaching tool, not an official valuation."
      ]).map(x=>`<li>${x}</li>`).join("")}</ul>
    </section>`;
  el.innerHTML=pageShell(fr?"Outils pour le desk taux":"Tools for the rates desk", fr?"Pricer obligataire marocain":"Moroccan bond pricer",
    fr?"Valorisation des titres de créance à taux fixe selon les modalités pratiques de l'AMMC (annexe II.2.N de la circulaire), avec un taux d'actualisation tiré de la dernière courbe de référence de Bank Al-Maghrib.":"Valuation of fixed-rate debt securities following the AMMC's practical rules (annex II.2.N of the circular), with a discount rate taken from Bank Al-Maghrib's latest reference curve.",
    dkIntro("pricer")+body);
  el.dataset.ready="1";
  const syncVis=()=>{
    el.querySelector(".pr-man").hidden = PRS.src==="curve" && prCurve().length>=2;
    el.querySelector(".pr-prime").hidden = PRS.issuer!=="prive";
  };
  const bindSeg=(id,key)=>document.getElementById(id).addEventListener("click",e=>{
    const b=e.target.closest("button[data-k]"); if(!b) return; PRS[key]=b.dataset.k;
    document.querySelectorAll("#"+id+" button").forEach(x=>x.classList.toggle("on",x===b)); syncVis(); prCalc(); });
  bindSeg("pr-issuer","issuer"); bindSeg("pr-src","src");
  document.getElementById("pr-form").addEventListener("input",prCalc);
  syncVis(); prCalc();
}
