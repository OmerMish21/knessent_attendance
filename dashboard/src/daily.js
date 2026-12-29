// ---------- daily analysis: what was unusual yesterday (data from dashboard/daily.py) ----------
let DY=0;
const dyClock=m=>hhmm(((m%1440)+1440)%1440);
const dyDur=m=>{ const h=Math.floor(m/60), r=Math.round(m%60), H=h===0?'':h===1?'שעה':h===2?'שעתיים':h+' שעות'; return !r? (H||'0 דקות') : (H? H+' ו-':'')+r+' דקות'; };
function dyDay(r){ const dt=new Date(r.date+'T00:00:00'), name=['ראשון','שני','שלישי','רביעי','חמישי','שישי','שבת'][dt.getDay()];
  const t=new Date(iso(new Date(new Date().toLocaleString('en-US',{timeZone:'Asia/Jerusalem'})))+'T00:00:00'); return {yest:Math.round((t-dt)/864e5)===1, long:`יום ${name}, ${dmy(dt)}`}; }
function dyFlag(f,m){ const w=m.gender==='אישה';
  if (f.kind==='dur') return `<li>${w?'שהתה':'שהה'} בבניין ${f.min?'לפחות ':''}<b>${dyDur(f.value)}</b><small>בדרך כלל ${dyDur(f.usual)} · כל הח״כים באותו יום ${dyDur(f.others)}</small></li>`;
  const v=f.kind==='arr'? (w?'הגיעה':'הגיע') : (w?'יצאה':'יצא');
  return `<li>${v} ב-<b>${dyClock(f.value)}</b>${f.value>=1440?' (אחרי חצות)':''}, ${f.dir>0?'מאוחר':'מוקדם'} מהרגיל<small>בדרך כלל ${dyClock(f.usual)} · כל הח״כים באותו יום ${dyClock(f.others)}</small></li>`; }
function dyChart(el,r){ // MKs in the building through the day, the plenum session shaded
  const f=frame(el,190,{t:16,r:12,b:24,l:34}), P=r.occupancy, x0=6*60, x1=Math.max(1440,Math.min(1740,60*Math.ceil((r.plenum? r.plenum.end : 1440)/60)+60));
  const max=niceMax(r.peak[1]), X=m=>f.m.l+f.iw*(m-x0)/(x1-x0), Y=v=>f.m.t+f.ih*(1-v/max);
  if (r.plenum){ svgEl('rect',{x:X(r.plenum.start),y:f.m.t,width:X(r.plenum.end)-X(r.plenum.start),height:f.ih,fill:css('--accent'),opacity:.12},f.svg);
    const t=svgEl('text',{x:(X(r.plenum.start)+X(r.plenum.end))/2,y:f.m.t-4,'text-anchor':'middle',class:'lbl'},f.svg); t.textContent='ישיבת המליאה'; }
  yAxis(f,max,2,fmt0);
  for (let m=x0;m<=x1;m+=180){ const t=svgEl('text',{x:X(m),y:f.m.t+f.ih+16,'text-anchor':'middle'},f.svg); t.textContent=dyClock(m); }
  const pts=P.filter(([m])=>m>=x0&&m<=x1); if (!pts.length) return;
  const line=pts.map(([m,v],i)=>`${i&&m-pts[i-1][0]<=60?'L':'M'}${X(m)},${Y(v)}`).join('');
  svgEl('path',{d:line,fill:'none',stroke:css('--accent'),'stroke-width':2.5,'stroke-linejoin':'round'},f.svg);
  const hit=svgEl('rect',{x:f.m.l,y:f.m.t,width:f.iw,height:f.ih,fill:'transparent'},f.svg);
  hit.addEventListener('mousemove',ev=>{ const b=f.svg.getBoundingClientRect(), m=x0+(ev.clientX-b.left-f.m.l)/f.iw*(x1-x0), p=pts.reduce((a,c)=>Math.abs(c[0]-m)<Math.abs(a[0]-m)?c:a); showTip(`<b>${dyClock(p[0])}</b><div>${p[1]} ח״כים בבניין</div>`,ev); }); hit.addEventListener('mouseleave',hideTip);
}
function dyWho(ids){ const by=new Map(); ids.forEach(i=>{ const m=MK[i]; if(!by.has(m.party)) by.set(m.party,[]); by.get(m.party).push(m); });
  return `<div class="dywho">${[...by].sort((a,b)=>b[1].length-a[1].length).map(([p,ms])=>`<div><span class="pt">${badge(p,16)}${esc(p)} (${ms.length})</span>${ms.sort((a,b)=>a.mk_name.localeCompare(b.mk_name,'he')).map(m=>mkLink(m)).join('')}</div>`).join('')}</div>`; }
function dyEvent(r){
  const late=r.events.filter(e=>(e.kind==='arr')===(e.dir<0)), dep=late.find(e=>e.kind==='dep'), dur=late.find(e=>e.kind==='dur'), arr=late.find(e=>e.kind==='arr'), P=r.plenum;
  if (!late.length){ return r.events.length? `<p class="note">היום הזה היה קצר מהרגיל לח״כים רבים, ולכן זה לא מדווח כחריגה אישית.</p>` : ''; }
  const title=r.note? r.note.title : P? `ישיבת מליאה עד ${dyClock(P.end)}` : 'נוכחות רחבה וארוכה מהרגיל';
  const facts=P? [[P.peak,'ח״כים בבניין בשיא הישיבה'],[dyDur(P.end-P.start),`נמשכה הישיבה, מ-${dyClock(P.start)}`],[dyClock(P.end),'הסתיימה'],[P.at_end,'ח״כים היו בבניין לקראת הסיום']] : [[r.peak[1],`ח״כים בבניין בשיא (${dyClock(r.peak[0])})`]];
  const main=dep||dur||arr, what={dep:'יצאו מאוחר מהרגיל שלהם',dur:'נשארו יותר זמן מהרגיל שלהם',arr:'הגיעו מוקדם מהרגיל שלהם'}[main.kind];
  const win=dep&&dep.window? ` ${dep.window[2]} ח״כים יצאו כמעט יחד, בין ${dyClock(dep.window[0])} ל-${dyClock(dep.window[1])}.` : '';
  return `<div class="dyev"><h3>${esc(title)}</h3>${r.note?`<p>${esc(r.note.summary)}</p>`:''}
    <div class="dyfacts">${facts.map(([v,l])=>`<div><b>${v}</b>${l}</div>`).join('')}</div>
    <p>${main.n} מתוך ${main.of} ח״כים שיש להם לפחות יום קודם אחד להשוואה ${what}.${win} זה אירוע רחב, ולכן הם לא מופיעים כחריגות אישיות.</p>
    <div class="chart" id="dyChart"></div>
    ${P? `<details><summary>מי היה בבניין לפחות חצי מהישיבה (${P.who.length})</summary>${dyWho(P.who)}</details>`:''}
    ${P&&P.votes.length? `<details><summary>ההצבעות במליאה (${P.votes.length})</summary><ul>${P.votes.map(([t,n])=>`<li><b>${dyClock(t)}</b> ${esc(n)}</li>`).join('')}</ul></details>`:''}
    ${P&&P.items.length? `<details><summary>על מה דנו (${P.items.length})</summary><ul>${P.items.map(n=>`<li>${esc(n)}</li>`).join('')}</ul></details>`:''}
    <p class="src">${r.note&&r.note.sources.length? 'מקורות: '+r.note.sources.map(s=>`<a href="${esc(s.url)}" target="_blank" rel="noopener">${esc(s.title)}</a>`).join(' · ')+'. ' : ''}${P?'שעות הישיבה וההצבעות: מאגר הנתונים של הכנסת.':''}</p></div>`;
}
function renderDaily(){
  const el=$('daySec'), L=ALL.daily||[]; if(!el) return; el.hidden=!L.length; if(!L.length) return;
  const r=L[DY]||L[0], D=dyDay(r), c=r.comparable;
  const ev=dyEvent(r), ppl=r.people.map(p=>({m:MK[p.mk],f:p.flags}));
  el.innerHTML=`<div class="dyh"><div><h2>${D.yest?'מה היה חריג אתמול?':'מה היה חריג?'}</h2><p class="sub">${D.long}. כל ח״כ מול ההרגלים שלו ומול שאר הח״כים באותו יום.</p></div>
      <select id="dySel" aria-label="יום">${L.map((x,i)=>`<option value="${i}" ${x===r?'selected':''}>${dyDay(x).long}</option>`).join('')}</select></div>
    ${ev}
    <div class="dyh4">חריגות אישיות${ppl.length?` (${ppl.length})`:''}</div>
    ${ppl.length? `<div class="dypeople">${ppl.map(p=>`<div class="dyp">${mkPhoto(p.m,'md')}<div><div class="n">${mkLink(p.m,'',false)}</div><div class="p">${esc(p.m.party)}</div><ul>${p.f.map(f=>dyFlag(f,p.m)).join('')}</ul></div></div>`).join('')}</div>` : `<p class="note">${Math.max(c.arr||0,c.dep||0,c.dur||0)? 'לא נמצאו חריגות אישיות ביום הזה.' : 'עדיין אין מספיק ימים קודמים להשוואה אישית ביום הזה.'}</p>`}
    <p class="note">השוואה אישית דורשת לפחות 3 ימי נוכחות קודמים. ביום הזה אפשר היה להשוות הגעה של ${c.arr||0} ח״כים, יציאה של ${c.dep||0} ומשך שהייה של ${c.dur||0}. האיסוף התחיל ב-${dmy(new Date(ALL.first_poll))}, והמספרים יגדלו עם הזמן.${r.stuck.length?` אצל ${r.stuck.length===1?'ח״כ אחד':r.stuck.length+' ח״כים'} ייתכן שהיציאה לא נרשמה, ולכן היא לא נבדקה.`:''} נוכחות היא בבניין, לא בהכרח באולם המליאה.</p>`;
  $('dySel').onchange=e=>{ DY=+e.target.value; renderDaily(); };
  if ($('dyChart')) dyChart($('dyChart'),r);
}
