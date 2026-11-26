/* Sending limit: top-bar chip with a face, the slots view, the Blocked contacts page and the deliverability ring on campaigns.
   Loaded after app.js and uses its helpers ($, esc, icon, heading, api, toast, state, modal, go, date, badge, download, field, refresh, render). */
paths.limit='<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>';
paths.blocked='<circle cx="12" cy="12" r="9"/><path d="M5.7 5.7l12.6 12.6"/>';

const LIM_WORD={green:'Plenty of room',amber:'Getting close',red:'Limit reached'};
const LIM_MOUTH={green:'M8 14.2q4 3.6 8 0',amber:'M8.5 15.2h7',red:'M8 16.6q4-3.6 8 0'};
const LIM_REASON={limit:'Daily limit hit',not_whatsapp:'Not on WhatsApp',payment:'Payment problem',ecosystem:'Meta held it back',experiment:'Meta experiment',other:'Other'};
let limBlocked=null,limSel=new Set(),limFilter='';

const limFace=l=>`<svg class="lim-face" viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9.5"/><circle class="e" cx="9" cy="9.7" r="1.15"/><circle class="e" cx="15" cy="9.7" r="1.15"/><path d="${LIM_MOUTH[l]||LIM_MOUTH.green}"/></svg>`;
const limTime=s=>s?new Intl.DateTimeFormat('en-GB',{timeZone:'Europe/Tirane',hour:'2-digit',minute:'2-digit'}).format(new Date(s)):'';
const limDay=s=>{if(!s)return '';const f=x=>new Intl.DateTimeFormat('en-CA',{timeZone:'Europe/Tirane'}).format(x),d=new Date(s),t=new Date();return f(d)===f(t)?'today':f(d)===f(new Date(t.getTime()+864e5))?'tomorrow':new Intl.DateTimeFormat('en-GB',{timeZone:'Europe/Tirane',day:'numeric',month:'short'}).format(d)};
const limWhen=s=>s?`${limDay(s)} ${limTime(s)}`:'';

const limIn=at=>{const m=Math.max(1,Math.round((new Date(at)-Date.now())/6e4)),h=Math.floor(m/60);return h?`${h}h ${m%60}m`:`${m} min`};
function limitChip(){const L=state.limit;if(!L||!L.verified)return '';
 const unl=L.cap==null,nf=(L.next_free||[])[0],lab=unl?'Sending limit':L.level==='green'||!nf?'Sending limit':`Next slot in ${limIn(nf.at)}`,
  t=unl?'No daily limit on this number':`${L.left} of ${L.cap} conversation slots left in the last 24 hours. ${LIM_WORD[L.level]}.${nf&&L.level!=='green'?' Next slot in '+limIn(nf.at)+'.':''} Click for details.`;
 return `<button type="button" class="lim-chip lim-${L.level}" id="lim-chip" data-action="limit-open" title="${esc(t)}" aria-label="${esc(t)}"><span class="lim-disc">${limFace(L.level)}</span><span class="lim-mid"><span class="lim-lab">${esc(lab)}</span>${unl?'':`<span class="lim-track"><i style="width:${L.pct}%"></i></span>`}</span><span class="lim-n"><b>${unl?'∞':L.left}</b><small>${unl?'no limit':'left of '+L.cap}</small></span></button>`}
function limitPaint(){const b=$('#lim-chip'),h=limitChip();
 if(!b){if(h){const c=$('.topbar .crumb');if(c){c.insertAdjacentHTML('afterend',h);bindAct(c.parentElement)}}return}
 if(!h){b.remove();return}const t=document.createElement('div');t.innerHTML=h;const n=t.firstElementChild;b.className=n.className;b.innerHTML=n.innerHTML;b.title=n.title;b.setAttribute('aria-label',n.getAttribute('aria-label'))}
async function limitPoll(){try{state.limit=await api('limit');limitPaint()}catch{}}

/* ---------- the slots view ---------- */
function limNextFree(L){return L.next_free&&L.next_free.length?`<ul class="lim-free">${L.next_free.map(x=>`<li><b>${limTime(x.at)}</b> <span>${limDay(x.at)} · in ${limIn(x.at)}</span><em>+${x.count} ${x.count===1?'slot':'slots'}</em></li>`).join('')}</ul>`:'<p class="hint">Nothing is holding a slot right now.</p>'}
function limUpcoming(L){const u=(L.upcoming||[]).filter(x=>x.audience);if(!u.length)return '<p class="hint">No scheduled campaign is waiting.</p>';
 return `<div class="table-wrap"><table class="lim-table"><thead><tr><th>Campaign</th><th>When</th><th>Reaches</th></tr></thead><tbody>${u.map(x=>{const ok=x.through>=x.audience;return `<tr><td>${esc(x.name)}</td><td>${esc(limWhen(x.at))}</td><td><span class="badge ${ok?'':'red'}">${x.through} of ${x.audience}</span>${ok?'':`<div class="hint">${x.too_big?'Bigger than the whole limit. Split it.':x.best_at?'Better at '+esc(limWhen(x.best_at)):''}</div>`}</td></tr>`}).join('')}</tbody></table></div>`}
function limRows(L){const q=limFilter.toLowerCase(),rows=(L.slots||[]).filter(s=>!q||`${s.name} ${s.phone} ${s.campaign_name}`.toLowerCase().includes(q));
 return rows.length?rows.map(s=>`<tr><td>${esc(s.name||'Unknown')}<div class="sub">${esc(s.phone)}</div></td><td>${esc(s.campaign_name)}</td><td>${esc(limWhen(s.at))}</td><td>${esc(limWhen(s.frees_at))}</td></tr>`).join(''):`<tr><td colspan="4" class="hint">${q?'Nobody matches that search.':'No slots are in use.'}</td></tr>`}
function limBody(L){const unl=L.cap==null,src={manual:'Set by you',meta:'Read from Meta ('+(L.tier||'').replace('TIER_','')+')',default:'Meta’s starting limit'}[L.source]||'';
 return `<div class="lim-head lim-${L.level}">${limFace(L.level)}<div><b>${LIM_WORD[L.level]}</b><span>${unl?'This number has no daily limit.':`${L.used} of ${L.cap} slots in use · ${L.left} left`}</span></div></div>
 ${unl?'':`<div class="lim-bar" role="img" aria-label="${L.pct}% used"><span class="lim-${L.level}" style="width:${L.pct}%"></span></div>`}
 <p class="hint">A slot is one person you started a conversation with using a template. It frees up 24 hours after your last message to them. ${src?`<b>${esc(src)}</b>${L.quality?' · quality '+esc(L.quality.toLowerCase()):''}.`:''} <button type="button" class="text-btn" data-lim-edit>Change limit</button></p>
 ${L.error?`<div class="notice amber">Could not read the limit from Meta: ${esc(L.error)}</div>`:''}
 <h3 class="lim-h">Slots freeing up</h3>${limNextFree(L)}
 <h3 class="lim-h">Scheduled campaigns</h3>${limUpcoming(L)}
 <h3 class="lim-h">Who is using a slot <span class="hint">(${(L.slots||[]).length})</span></h3>
 <input type="search" id="lim-q" placeholder="Search by name, number or campaign" value="${esc(limFilter)}" aria-label="Search slots">
 <div class="table-wrap lim-scroll"><table class="lim-table"><thead><tr><th>Person</th><th>Campaign</th><th>Took the slot</th><th>Frees up</th></tr></thead><tbody id="lim-rows">${limRows(L)}</tbody></table></div>
 ${L.blocked?`<div class="notice" style="margin-top:16px">${L.blocked} ${L.blocked===1?'person was':'people were'} blocked by the limit. <button type="button" class="text-btn" data-lim-blocked>See them</button></div>`:''}`}
/* Click on the dimmed area (or the × / Escape) closes a dialog. A text selection that merely ends outside does not. */
function limOutside(m){const bd=m.closest('.modal-backdrop');if(!bd)return;let down=false;bd.addEventListener('mousedown',e=>{down=e.target===bd});bd.addEventListener('click',e=>{if(e.target===bd&&down)m.querySelector('#modal-close')?.click();down=false});m.querySelector('.lim-x')?.addEventListener('click',()=>m.querySelector('#modal-close')?.click())}
async function limitOpen(){limFilter='';let L;try{L=await api('limit/detail')}catch(e){return toast(e.message)}
 state.limit={...state.limit,...L};limitPaint();
 modal('Sending limit','<button type="button" class="lim-x" aria-label="Close">×</button>'+limBody(L),null,null,{close:'Close'});const m=$('.modal');if(!m)return;m.classList.add('lim-modal');limOutside(m);
 $('#lim-q')?.addEventListener('input',e=>{limFilter=e.target.value;$('#lim-rows').innerHTML=limRows(L)});
 m.querySelector('[data-lim-blocked]')?.addEventListener('click',()=>{$('.modal-backdrop')?.remove();go('blocked')});
 m.querySelector('[data-lim-edit]')?.addEventListener('click',()=>{$('.modal-backdrop')?.remove();limitEdit(L)})}
function limitEdit(L){modal('Change the limit',`<p>Verdant reads your limit from Meta. If it is wrong, or you want a safer number, set your own. Leave it empty to go back to Meta’s value.</p><label class="field" style="margin-top:14px"><span>Conversations per 24 hours</span><input type="number" min="1" name="cap" value="${L.source==='manual'?L.cap:''}" placeholder="${L.cap??250}"></label>`,'Save',async()=>{const v=$('.modal [name="cap"]').value.trim();await api('limit/set',{cap:v});await limitPoll();toast('Limit updated')});limOutside($('.modal'))}

/* ---------- blocked contacts ---------- */
async function blockedLoad(){try{limBlocked=await api('blocked');limSel=new Set([...limSel].filter(id=>limBlocked.people.some(p=>p.contact_id===id)))}catch(e){toast(e.message)}if(page==='blocked'){render()}}
function blockedPage(){const D=limBlocked,acts=`<button class="btn secondary" data-nav="contacts">← Back to contacts</button>`;
 if(!D)return heading('Blocked by the limit','People Meta would not let you message because of the daily limit.',acts)+`<div class="empty"><p>Loading…</p></div>`;
 const P=D.people,all=P.length&&limSel.size===P.length,n=limSel.size,tgt=n?`${n} selected`:`all ${P.length}`;
 return heading('Blocked by the limit','People Meta would not let you message because of the daily limit. Collect them and send to them in a later campaign.',acts)
 +`<div class="metrics lim-metrics">${metric('Waiting for a retry',D.total,'Never reached since the limit hit','blocked')}${metric('Reached since',D.reached_later,'Got a later message, so not listed','check')}</div>`
 +(P.length?`<section class="panel"><div class="panel-head"><div><h2>${D.total} ${D.total===1?'person':'people'}</h2><p class="hint">${n?n+' selected':'Nobody selected. Actions below use everyone.'}</p></div><div class="actions"><button class="btn" data-action="blocked-list">${icon('plus')}Make a list (${tgt})</button><button class="btn secondary" data-action="blocked-csv">Export CSV</button><button class="btn secondary" data-action="blocked-xlsx">Export Excel</button></div></div>
 <div class="table-wrap"><table class="lim-table"><thead><tr><th class="col-chk"><input type="checkbox" id="lim-all" aria-label="Select everyone" ${all?'checked':''}></th><th>Name</th><th>Phone</th><th>Campaign</th><th>Last tried</th></tr></thead><tbody>${P.map(p=>`<tr><td class="col-chk"><input type="checkbox" data-lim-pick="${p.contact_id}" aria-label="Select ${esc(p.name||p.phone)}" ${limSel.has(p.contact_id)?'checked':''}></td><td>${esc(p.name||'Unknown')}</td><td>${esc(p.phone)}</td><td>${p.campaigns.map(c=>`<span class="mini-chip lname">${esc(c.name)}</span>`).join('')}</td><td>${esc(date(p.last_at))}</td></tr>`).join('')}</tbody></table></div></section>`
 :empty('Nobody is stuck','Everyone the limit blocked has been reached since.','','check'))}
function blockedBind(){$('#lim-all')?.addEventListener('change',e=>{limSel=e.target.checked?new Set(limBlocked.people.map(p=>p.contact_id)):new Set();render()});
 document.querySelectorAll('[data-lim-pick]').forEach(b=>b.onchange=()=>{const id=+b.dataset.limPick;b.checked?limSel.add(id):limSel.delete(id);render()})}
const limPeople=()=>{const P=limBlocked?.people||[];return limSel.size?P.filter(p=>limSel.has(p.contact_id)):P};
function blockedMakeList(){const P=limPeople();if(!P.length)return toast('Nobody to add yet');
 modal('Make a list',`<p><b>${P.length}</b> ${P.length===1?'person':'people'} will go into a new list. Use it as the audience of your next campaign.</p>`+field('List name','name','Blocked '+new Intl.DateTimeFormat('en-GB',{timeZone:'Europe/Tirane',day:'numeric',month:'short'}).format(new Date()),'text','Pick a name you will recognise.'),'Create list',async()=>{const r=await api('list/create',{name:$('.modal [name="name"]').value,contact_ids:P.map(p=>p.contact_id)});await refresh();toast(`List “${r.name}” created with ${r.added} people`)});limOutside($('.modal'))}
function blockedCsv(){const P=limPeople();if(!P.length)return toast('Nobody to export yet');download('blocked-by-limit-'+new Date().toISOString().slice(0,10)+'.csv',[['Name','Phone','Campaign','Last tried'],...P.map(p=>[p.name,p.phone,p.campaigns.map(c=>c.name).join('; '),p.last_at])])}
async function blockedXlsx(){const P=limPeople();if(!P.length)return toast('Nobody to export yet');const r=await api('blocked/xlsx',{ids:limSel.size?[...limSel]:null});const bin=atob(r.data),u=new Uint8Array(bin.length);for(let i=0;i<bin.length;i++)u[i]=bin.charCodeAt(i);
 const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([u],{type:'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'}));a.download=r.filename;document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(a.href),5000);toast('Downloaded '+r.filename)}
function limitAction(a){if(a==='limit-open')return limitOpen();if(a==='blocked-list')return blockedMakeList();if(a==='blocked-csv')return blockedCsv();if(a==='blocked-xlsx')return blockedXlsx()}

/* ---------- deliverability ring on campaigns ---------- */
function scoreTip(s){const f=s.failed||{},fails=Object.entries(f).map(([k,v])=>`${v} ${(LIM_REASON[k]||k).toLowerCase()}`).join(', ');let h;
 if(s.mode==='actual')h=`<b>${s.ok} of ${s.attempted}</b> messages got through${s.waiting?` and ${s.waiting} are still waiting`:''}.${fails?` Lost: ${fails}.`:''}`;
 else if(s.mode==='forecast')h=`Forecast: <b>${s.through} of ${s.audience}</b> people can be reached at ${esc(limWhen(s.at))} with the limit as it is.`;
 else h=`If you sent it now, <b>${s.through} of ${s.audience}</b> people would be reached.`;
 let adv='';if(s.too_big)adv='This audience is bigger than the whole daily limit. Split it across days.';else if(s.best_at&&((s.mode==='actual'&&s.blocked)||(s.mode!=='actual'&&s.through<s.audience)))adv=`Best time to send ${s.mode==='actual'?'the blocked people':'it'}: <b>${esc(limWhen(s.best_at))}</b>, when ${s.best_room} slots are free.`;
 return `<div class="sc-tip" role="tooltip"><b>Deliverability ${s.score}</b><span>${{actual:'How much of this campaign got through.',forecast:'How much of this scheduled campaign will get through.',if_now:'How much of this draft would get through today.'}[s.mode]}</span><p>${h}</p>${adv?`<p class="sc-adv">${adv}</p>`:''}<small>90+ good · 60–89 at risk · under 60 poor. Based on the ${state.limit?.cap??''} daily conversation limit.</small></div>`}
const SC_WORD={green:'Good',amber:'At risk',red:'Poor'};
function scoreSub(s){const n=`${s.mode==='actual'?s.ok:s.through} of ${s.mode==='actual'?s.attempted:s.audience}`;return s.mode==='actual'?n+' got through':s.mode==='forecast'?n+' expected':n+' if sent now'}
function scoreCell(id){const s=state.scores&&state.scores[id];if(!s)return '<span class="sc-none" title="Scores appear once a template campaign has been sent or scheduled">–</span>';
 const C=2*Math.PI*15,d=C*s.score/100;
 return `<span class="sc sc-${s.level}${s.mode!=='actual'?' sc-soft':''}" tabindex="0" aria-label="Deliverability ${s.score} out of 100, ${SC_WORD[s.level]}. ${esc(scoreSub(s))}"><span class="sc-ring"><svg viewBox="0 0 36 36" aria-hidden="true"><circle class="bg" cx="18" cy="18" r="15"/>${s.score>0?`<circle class="fg" cx="18" cy="18" r="15" stroke-dasharray="${d.toFixed(1)} ${C.toFixed(1)}" transform="rotate(-90 18 18)"/>`:''}</svg><b>${s.score}</b></span><span class="sc-txt"><b>${SC_WORD[s.level]}</b><small>${esc(scoreSub(s))}</small></span>${scoreTip(s)}</span>`}

setInterval(()=>{if($('.app')&&!document.hidden)limitPoll()},60000);

/* The ring's explanation is copied to the page itself while it is open, so no table cell, panel or theme effect can sit on top of it or clip it. */
(function(){let cur=null,tip=null;const hide=()=>{if(tip){tip.remove();tip=null}if(cur){cur.classList.remove('on');cur=null}};
 const show=el=>{if(cur===el)return;hide();const src=el.querySelector('.sc-tip');if(!src)return;cur=el;el.classList.add('on');tip=src.cloneNode(true);tip.classList.add('float');document.body.append(tip);
  const r=el.getBoundingClientRect(),w=Math.min(300,innerWidth-16);tip.style.width=w+'px';
  const left=Math.max(8,Math.min(r.left,innerWidth-w-8));tip.style.left=left+'px';
  const h=tip.offsetHeight;let top=r.bottom+8;if(top+h>innerHeight-8&&r.top-h-8>8)top=r.top-h-8;tip.style.top=top+'px'};
 document.addEventListener('mouseover',e=>{const el=e.target.closest&&e.target.closest('.sc');if(el)show(el);else hide()});
 document.addEventListener('focusin',e=>{const el=e.target.closest&&e.target.closest('.sc');if(el)show(el)});
 document.addEventListener('focusout',e=>{if(e.target.closest&&e.target.closest('.sc'))hide()});
 document.addEventListener('click',e=>{const el=e.target.closest&&e.target.closest('.sc');if(el)show(el);else hide()});
 document.addEventListener('keydown',e=>{if(e.key==='Escape')hide()});
 window.addEventListener('scroll',hide,true)})();
