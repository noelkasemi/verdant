/* Reports: period picker, charts, campaign drill-down, message list, link clicks, audience and exports.
   Loaded after app.js and uses its helpers ($, esc, icon, heading, api, toast, state, sender, page, go, badge). */
paths.download='<path d="M12 4v11m-5-5 5 5 5-5M4 20h16"/>';
paths.link='<path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1"/>';
paths.alert='<path d="M12 4 2.5 20h19L12 4ZM12 10v5M12 17.5v.5"/>';
paths.reply='<path d="M9 14 4 9l5-5M4 9h10a6 6 0 0 1 6 6v3"/>';
paths.back='<path d="M20 12H4m6-6-6 6 6 6"/>';
paths.info='<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8v.5"/>';

const RP_PERIODS=[['today','Today'],['7','7 days'],['14','14 days'],['30','30 days'],['60','60 days'],['90','90 days'],['365','12 months'],['all','All time']];
const RP_TABS=[['overview','Overview'],['campaigns','Campaigns'],['messages','Messages'],['replies','Replies'],['spend','Spend'],['links','Links'],['audience','Audience']];
const RP_SERIES={attempted:{name:'Sent',c:'sent'},delivered:{name:'Delivered',c:'delivered'},read:{name:'Read',c:'read'},replied:{name:'Replied',c:'replied'},clicks:{get name(){return rpLbl()},c:'clicks'}};
function rpGa(){return !!(rp.data&&rp.data.links&&rp.data.links.ga4&&rp.data.links.ga4.on)}
function rpLbl(){return rpGa()?'Link visits':'Link clicks'}
const RP_DAYS=['Mon','Tue','Wed','Thu','Fri','Sat','Sun'];
const RP_STATUS={read:'Read',delivered:'Delivered',sent:'Sent',accepted:'Sent',failed:'Failed',queued:'Waiting to send',sending:'Sending',skipped:'Skipped',uncertain:'Unclear',cancelled:'Cancelled'};
const rpGet=(k,d)=>{try{return localStorage.getItem('verdant_rp_'+k)??d}catch{return d}};
const rpPut=(k,v)=>{try{localStorage.setItem('verdant_rp_'+k,v)}catch{}};
let rp={days:rpGet('days','30'),from:'',to:'',campaign:'',list:'',tests:false,compare:rpGet('compare','1')==='1',tab:rpGet('tab','overview'),data:null,at:0,loading:false,err:'',seq:0,sender:null,
  clk:null,clkAt:0,sp:null,spAt:0,focus:'attempted',vis:new Set(['attempted','delivered','read']),heat:'read',campId:null,camp:null,campErr:'',campSeq:0,
  msg:{page:1,q:'',status:'all',data:null,loading:false,err:'',seq:0},rep:{page:1,q:'',data:null,loading:false,err:'',seq:0},sort:{key:'last',dir:-1},cq:'',audVis:new Set(['new','inbound','left'])};
if(!RP_TABS.some(t=>t[0]===rp.tab))rp.tab='overview';
if(!RP_PERIODS.some(p=>p[0]===rp.days))rp.days='30';

/* ---------- small helpers ---------- */
const rpN=n=>new Intl.NumberFormat('en-US').format(Math.round(n||0));
const rpPct=x=>x==null?'–':(x*100<10&&x>0&&Math.round(x*1000)%10?(x*100).toFixed(1):Math.round(x*100))+'%';
const rpD=iso=>new Date(String(iso).slice(0,10)+'T12:00:00');
const rpFmt=(d,o)=>new Intl.DateTimeFormat('en-GB',{...o,timeZone:'UTC'}).format(d);
const rpShort=iso=>rpFmt(rpD(iso),{day:'numeric',month:'short'});
const rpLong=iso=>rpFmt(rpD(iso),{weekday:'short',day:'numeric',month:'short'});
const rpFull=iso=>rpFmt(rpD(iso),{day:'numeric',month:'short',year:'numeric'});
const rpRange=p=>p.from===p.to?rpFull(p.from):(rpD(p.from).getUTCFullYear()===rpD(p.to).getUTCFullYear()?rpShort(p.from):rpFull(p.from))+' – '+rpFull(p.to);
const rpNice=v=>{if(v<=0)return 1;const m=10**Math.floor(Math.log10(v)),n=v/m;return(n<=1?1:n<=2?2:n<=5?5:10)*m};
const rpKeyOf=(c,k)=>k==='delivered'?c.delivered:c[k];
const rpDaily=(d,k)=>d.daily.map(x=>k==='delivered'?x.delivered+x.read:x[k]);
const rpAt=iso=>iso?new Intl.DateTimeFormat('en-GB',{timeZone:'Europe/Tirane',day:'numeric',month:'short',hour:'2-digit',minute:'2-digit'}).format(new Date(iso)):'';
const rpHour=h=>String(h).padStart(2,'0')+':00';
const rpCamp=id=>state.campaigns.find(c=>c.id===id);
function rpBadge(s){const cls=s==='failed'?'red':['queued','sending','uncertain'].includes(s)?'amber':['skipped','cancelled','sent','accepted'].includes(s)?'gray':'';return `<span class="badge ${cls}">${esc(RP_STATUS[s]||s)}</span>`}
function rpSpark(vals,c){const n=vals.length;if(n<2||!vals.some(v=>v))return '<svg class="rp-spark" viewBox="0 0 100 28" aria-hidden="true"><path d="M0 26H100" class="rp-spark-flat"/></svg>';const m=Math.max(...vals,1),pts=vals.map((v,i)=>[i*100/(n-1),26-24*v/m]);return `<svg class="rp-spark" viewBox="0 0 100 28" preserveAspectRatio="none" aria-hidden="true"><path d="M${pts.map(p=>p[0].toFixed(1)+' '+p[1].toFixed(1)).join('L')}" class="rp-spark-line" style="stroke:var(--rp-${c})"/></svg>`}
function rpDelta(cur,prev,rate,bad){if(!rp.compare||prev==null||cur==null)return '';let t,up;if(rate){const d=Math.round((cur-prev)*100);if(!d)return '<span class="rp-delta flat">no change</span>';t=(d>0?'+':'−')+Math.abs(d)+' pts';up=d>0}else{if(!prev)return cur?'<span class="rp-delta flat">new</span>':'';const d=Math.round((cur-prev)/prev*100);if(!d)return '<span class="rp-delta flat">no change</span>';t=(d>0?'+':'−')+Math.abs(d)+'%';up=d>0}return `<span class="rp-delta ${(up!==!!bad)?'good':'bad'}" data-tip="Compared with the previous period">${up?'▲':'▼'} ${t}</span>`}

/* ---------- tooltip shared by every chart ---------- */
let rpTipEl=null;
function rpTip(html,x,y){if(!rpTipEl){rpTipEl=document.createElement('div');rpTipEl.className='rp-tip';rpTipEl.setAttribute('role','tooltip');document.body.append(rpTipEl)}if(html==null){rpTipEl.classList.remove('on');return}rpTipEl.innerHTML=html;rpTipEl.classList.add('on');const w=rpTipEl.offsetWidth,h=rpTipEl.offsetHeight;let l=x+16,t=y-h-12;if(l+w>innerWidth-8)l=x-w-16;if(l<8)l=8;if(t<8)t=y+18;if(phoneUI.screen.matches)t=Math.max(8,Math.min(t,innerHeight-h-12));rpTipEl.style.left=l+'px';rpTipEl.style.top=t+'px'}
const rpPink=x=>{try{return window.Pink&&Pink.isOn()?(Pink.tr(x)||x):x}catch{return x}};
const rpTipHtml=t=>(t.dataset.tipTitle?`<div class="rp-tip-h">${esc(rpPink(t.dataset.tipTitle))}</div>`:'')+'<span>'+esc(rpPink(t.dataset.tip)).replace(/\n/g,'<br>')+'</span>';
let rpPin=false;
const rpTipTarget=e=>{const t=e.target.closest&&e.target.closest('[data-tip]');return t&&!t.closest('.rp-chart')?t:null};
document.addEventListener('pointerover',e=>{const t=rpTipTarget(e);if(t){rpPin=e.pointerType==='touch';rpTip(rpTipHtml(t),e.clientX,e.clientY)}else if(rpPin&&!(e.target.closest&&e.target.closest('.rp-tip'))){rpPin=false;rpTip(null)}});
document.addEventListener('pointermove',e=>{const t=rpTipTarget(e);if(t&&!rpPin&&rpTipEl&&rpTipEl.classList.contains('on'))rpTip(rpTipHtml(t),e.clientX,e.clientY)});
document.addEventListener('pointerout',e=>{if(!rpPin&&rpTipTarget(e))rpTip(null)});
document.addEventListener('focusin',e=>{const t=e.target.closest&&e.target.closest('.rp-help');if(t){const r=t.getBoundingClientRect();rpTip(rpTipHtml(t),r.left+r.width/2,r.top)}});
document.addEventListener('focusout',e=>{if(e.target.closest&&e.target.closest('.rp-help'))rpTip(null)});
addEventListener('scroll',()=>{rpPin=false;rpTip(null)},{passive:true});
/* a soft light follows the pointer across the glass cards */
document.addEventListener('pointermove',e=>{if(e.pointerType==='touch')return;const t=e.target.closest&&e.target.closest('.rp-card,.rp-kpi,.rp-hero');if(!t)return;const r=t.getBoundingClientRect();t.style.setProperty('--mx',(e.clientX-r.left)+'px');t.style.setProperty('--my',(e.clientY-r.top)+'px')},{passive:true});

// Let a tap leave the values visible. Clear on the next touch or scroll.
function dismissTouchChart(e){
  if(!phoneUI.screen.matches || (e.type==='pointerdown' && e.target.closest('.rp-tip')))return;
  const chart=$('.rp-chart:has(.rp-cross[visibility=visible],.rp-bar-r.dim)');
  if(!chart)return;
  chart.querySelectorAll('.rp-cross,.rp-hv').forEach(el=>el.setAttribute('visibility','hidden'));
  chart.querySelectorAll('.rp-bar-r.dim').forEach(el=>el.classList.remove('dim'));
  rpTip(null);
}
document.addEventListener('pointerdown',dismissTouchChart,true);
addEventListener('scroll',dismissTouchChart,{passive:true});

/* ---------- line chart ---------- */
function rpSm(pts){if(pts.length<3)return pts.map((p,i)=>(i?'L':'M')+p[0].toFixed(1)+' '+p[1].toFixed(1)).join('');const n=pts.length,dx=[],m=[],t=[];for(let i=0;i<n-1;i++){dx[i]=pts[i+1][0]-pts[i][0];m[i]=(pts[i+1][1]-pts[i][1])/(dx[i]||1)}t[0]=m[0];t[n-1]=m[n-2];for(let i=1;i<n-1;i++)t[i]=m[i-1]*m[i]<=0?0:(m[i-1]+m[i])/2;let d='M'+pts[0][0].toFixed(1)+' '+pts[0][1].toFixed(1);for(let i=0;i<n-1;i++){const h=dx[i]/3;d+='C'+(pts[i][0]+h).toFixed(1)+' '+(pts[i][1]+t[i]*h).toFixed(1)+' '+(pts[i+1][0]-h).toFixed(1)+' '+(pts[i+1][1]-t[i+1]*h).toFixed(1)+' '+pts[i+1][0].toFixed(1)+' '+pts[i+1][1].toFixed(1)}return d}
function rpLine(el,cfg){
  const W=Math.max(280,el.clientWidth||720),H=cfg.h||280,L=46,R=16,T=14,B=30,pw=W-L-R,ph=H-T-B,n=cfg.labels.length;
  const max=rpNice(Math.max(1,...cfg.series.flatMap(s=>s.vals))),x=i=>n>1?L+pw*i/(n-1):L+pw/2,y=v=>T+ph-ph*v/max;
  let g='';
  for(let i=0;i<=4;i++){const v=max*(4-i)/4,gy=T+ph*i/4;g+=`<line x1="${L}" x2="${L+pw}" y1="${gy}" y2="${gy}" class="rp-gl"/><text x="${L-8}" y="${gy+4}" text-anchor="end" class="rp-axis">${(cfg.axis||cfg.fmt||rpN)(v)}</text>`}
  const step=Math.max(1,Math.ceil(n/Math.max(2,Math.floor(pw/78))));
  for(let i=0;i<n;i+=step)g+=`<text x="${x(i)}" y="${H-9}" text-anchor="middle" class="rp-axis">${esc(cfg.labels[i])}</text>`;
  let lines='',dots='',defs='';
  for(const s of cfg.series){
    if(n===1){dots+=`<circle cx="${x(0)}" cy="${y(s.vals[0])}" r="5" class="rp-end" style="fill:var(--rp-${s.c})"/>`;continue}
    if(s.area&&!s.prev){const id='rpa'+(rpLine.n=(rpLine.n||0)+1);defs+=`<linearGradient id="${id}" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="var(--rp-${s.c})" stop-opacity=".34"/><stop offset="1" stop-color="var(--rp-${s.c})" stop-opacity="0"/></linearGradient>`;
      lines+=`<path d="${rpSm(s.vals.map((v,i)=>[x(i),y(v)]))}L${x(n-1).toFixed(1)} ${T+ph}L${x(0).toFixed(1)} ${T+ph}Z" fill="url(#${id})" stroke="none"/>`}
    lines+=`<path d="${rpSm(s.vals.map((v,i)=>[x(i),y(v)]))}" class="rp-line${s.prev?' prev':''}" style="stroke:var(--rp-${s.c})"/>`;
    if(!s.prev)dots+=`<circle cx="${x(n-1)}" cy="${y(s.vals[n-1])}" r="4.5" class="rp-end" style="fill:var(--rp-${s.c})"/>`}
  const hover=cfg.series.filter(s=>!s.prev).map((s,i)=>`<circle r="4.5" class="rp-end rp-hv" data-s="${esc(s.key)}" style="fill:var(--rp-${s.c})" visibility="hidden"/>`).join('');
  el.innerHTML=`<svg viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="img" aria-label="${esc(cfg.label||'Chart')}"><defs>${defs}</defs>${g}${lines}${dots}<line class="rp-cross" y1="${T}" y2="${T+ph}" visibility="hidden"/>${hover}<rect x="${L}" y="${T}" width="${pw}" height="${ph}" fill="transparent" class="rp-hit"/></svg>`;
  const svg=el.querySelector('svg'),cross=svg.querySelector('.rp-cross'),hv=[...svg.querySelectorAll('.rp-hv')];
  const show=(e)=>{if(!n)return;const r=svg.getBoundingClientRect(),px=(e.clientX-r.left)*W/r.width,i=Math.max(0,Math.min(n-1,Math.round(n>1?(px-L)/pw*(n-1):0)));
    cross.setAttribute('x1',x(i));cross.setAttribute('x2',x(i));cross.setAttribute('visibility','visible');
    hv.forEach(c=>{const s=cfg.series.find(q=>q.key===c.dataset.s&&!q.prev);c.setAttribute('cx',x(i));c.setAttribute('cy',y(s.vals[i]));c.setAttribute('visibility','visible')});
    const rows=cfg.series.map(s=>`<div class="rp-tip-row"><i class="${s.prev?'prev':''}" style="${s.prev?'border-color:':'background:'}var(--rp-${s.c})"></i><span>${esc(s.name)}</span><b>${(cfg.fmt||rpN)(s.vals[i])}</b></div>`).join('');
    rpTip(`<div class="rp-tip-h">${esc(cfg.tips?cfg.tips[i]:cfg.labels[i])}</div>${rows}`,e.clientX,e.clientY)};
  const hide=()=>{cross.setAttribute('visibility','hidden');hv.forEach(c=>c.setAttribute('visibility','hidden'));rpTip(null)};
  const hit=svg.querySelector('.rp-hit');hit.addEventListener('pointermove',show);hit.addEventListener('pointerdown',show);hit.addEventListener('pointerleave',e=>{if(e.pointerType!=='touch'||!phoneUI.screen.matches)hide()});
  hit.addEventListener('pointercancel',hide);
}

/* ---------- stacked bar chart (money per day) ---------- */
function rpBars(el,cfg){
  const W=Math.max(280,el.clientWidth||720),H=cfg.h||260,L=52,R=12,T=14,B=30,pw=W-L-R,ph=H-T-B,n=cfg.labels.length,F=cfg.fmt||rpN;
  const tot=cfg.labels.map((_,i)=>cfg.series.reduce((a,s)=>a+(s.vals[i]||0),0)),max=rpNice(Math.max(.01,...tot)),slot=pw/Math.max(1,n),bw=Math.max(3,Math.min(36,slot*.7));
  let g='';for(let i=0;i<=4;i++){const v=max*(4-i)/4,gy=T+ph*i/4;g+=`<line x1="${L}" x2="${L+pw}" y1="${gy}" y2="${gy}" class="rp-gl"/><text x="${L-8}" y="${gy+4}" text-anchor="end" class="rp-axis">${(cfg.axis||F)(v)}</text>`}
  const step=Math.max(1,Math.ceil(n/Math.max(2,Math.floor(pw/78))));
  for(let i=0;i<n;i+=step)g+=`<text x="${(L+slot*(i+.5)).toFixed(1)}" y="${H-9}" text-anchor="middle" class="rp-axis">${esc(cfg.labels[i])}</text>`;
  let bars='',hits='';
  for(let i=0;i<n;i++){let y0=T+ph;const x=L+slot*(i+.5)-bw/2;
    for(const s of cfg.series){const v=s.vals[i]||0;if(v<=0)continue;const h=Math.max(2,ph*v/max);y0-=h;bars+=`<rect x="${x.toFixed(1)}" y="${y0.toFixed(1)}" width="${bw.toFixed(1)}" height="${h.toFixed(1)}" rx="${Math.min(9,bw/2).toFixed(1)}" class="rp-bar-r" data-i="${i}" style="fill:var(--rp-${s.c})"/>`}
    hits+=`<rect x="${(L+slot*i).toFixed(1)}" y="${T}" width="${slot.toFixed(1)}" height="${ph}" fill="transparent" data-i="${i}" class="rp-bhit"/>`}
  el.innerHTML=`<svg viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="img" aria-label="${esc(cfg.label||'Chart')}">${g}${bars}${hits}</svg>`;
  const svg=el.querySelector('svg'),dim=i=>svg.querySelectorAll('.rp-bar-r').forEach(r=>r.classList.toggle('dim',i!=null&&+r.dataset.i!==i));
  const show=e=>{const b=e.target.closest('.rp-bhit');if(!b)return;const i=+b.dataset.i;dim(i);
    const rows=cfg.series.filter(s=>s.vals[i]).map(s=>`<div class="rp-tip-row"><i style="background:var(--rp-${s.c})"></i><span>${esc(s.name)}</span><b>${F(s.vals[i])}</b></div>`).join('');
    rpTip(`<div class="rp-tip-h">${esc(cfg.tips?cfg.tips[i]:cfg.labels[i])}</div>${rows||'<span>Nothing spent</span>'}${rows&&cfg.series.length>1?`<div class="rp-tip-row rp-tip-total"><span>Total</span><b>${F(tot[i])}</b></div>`:''}`,e.clientX,e.clientY)};
  svg.addEventListener('pointermove',show);svg.addEventListener('pointerdown',show);svg.addEventListener('pointerleave',e=>{if(e.pointerType!=='touch'||!phoneUI.screen.matches){dim(null);rpTip(null)}})}

/* ---------- loading ---------- */
function rpQuery(o={}){const q=new URLSearchParams();if(rp.days==='custom'&&rp.from){q.set('from',rp.from);q.set('to',rp.to||rp.from)}else q.set('days',rp.days);if(rp.campaign)q.set('campaign',rp.campaign);if(rp.list)q.set('list',rp.list);if(rp.tests)q.set('tests','1');for(const[k,v]of Object.entries(o))if(v!==undefined&&v!=='')q.set(k,v);return q.toString()}
async function rpLoad(silent){
  const my=++rp.seq;if(!silent){rp.loading=true;rp.err='';rpPaint()}
  try{const d=await api('report?'+rpQuery());if(my!==rp.seq)return;rp.data=d;rp.at=Date.now();rp.err=''}
  catch(e){if(my!==rp.seq)return;if(!silent||!rp.data)rp.err=e.message}
  rp.loading=false;if(my!==rp.seq)return;rpPaint();if(rp.tab==='messages')rpLoadMsgs();if(rp.tab==='replies')rpLoadReplies();rpClicks();rpSpendLoad()}
/* Link visits from Google Analytics: ask the server to read Google (at most every 10 minutes), then reload the numbers if anything came in. */
async function rpClicks(force){
  if(!force&&rp.clkAt&&Date.now()-rp.clkAt<600000)return;
  rp.clkAt=Date.now();
  try{const r=await api('report/ga4'+(force?'?force=1':'')),was=rpGa();rp.clk=r;
    if(r.synced||r.on!==was)await rpLoad(true);else if(page==='reports')rpPaint()}
  catch(e){rp.clk={configured:true,on:false,error:e.message};if(page==='reports')rpPaint()}}
function rpGa4Connect(){const clk=rp.clk||{},has=!!clk.has_key,email=clk.service_account||'';
  modal('Connect Google Analytics',`<p class="hint" style="margin:-4px 0 14px">Verdant only reads visit numbers. Nothing in Google Analytics is changed.</p>`+
    field('Property ID','ga4_property',clk.property||'','text','In Google Analytics: Admin → Property details. A number of about nine digits.')+
    `<label class="field"><span>Google key file</span><textarea name="ga4_key" rows="7" spellcheck="false" autocomplete="off" placeholder="${has?'A key is already saved. Leave this empty to keep using it, or paste a new one.':'Open the .json key file in Notepad, press Ctrl+A then Ctrl+C, and paste it here.'}"></textarea><div class="hint">${email?'This key’s email address must be a Viewer on your Google Analytics property: '+esc(email):'The key’s email address must be added as a Viewer on your Google Analytics property.'}</div></label>`,
    'Connect',async()=>{const r=await api('report/ga4/connect',{property:mv('ga4_property').value,key:mv('ga4_key').value});
      rp.clk=r;rp.clkAt=Date.now();await rpLoad(true);toast('Google Analytics is connected')},{close:'Cancel'})}
function rpGa4Off(){modal('Disconnect Google Analytics?','<p>Verdant stops reading visits and forgets the saved key for this WhatsApp number. Visits it already saved are kept and come back if you connect again.</p>','Disconnect',async()=>{
  rp.clk=await api('report/ga4/disconnect',{});rp.clkAt=Date.now();await rpLoad(true);toast('Google Analytics is disconnected')},{close:'Keep it',danger:true})}
async function rpLoadMsgs(){const m=rp.msg,my=++m.seq;m.loading=true;m.err='';rpPaintMsgs();
  try{const d=await api('report/messages?'+rpQuery({page:m.page,size:25,q:m.q,status:m.status}));if(my!==m.seq)return;m.data=d;m.page=d.page}catch(e){if(my!==m.seq)return;m.err=e.message}
  m.loading=false;rpPaintMsgs()}
async function rpOpenCamp(id){rp.campId=id;rp.camp=null;rp.campErr='';rp.tab='campaigns';rpPut('tab','campaigns');const my=++rp.campSeq;rpPaint();scrollTo({top:0});
  try{const d=await api('report/campaign?id='+id+'&'+rpQuery());if(my!==rp.campSeq)return;rp.camp=d}catch(e){if(my!==rp.campSeq)return;rp.campErr=e.message}rpPaint()}

/* ---------- page ---------- */
function reports(){
  return heading('Reports','How your messages are doing: who got them, who read them, who replied, who clicked and what it all cost.',
    `<div class="rp-menu" id="rp-menu"><button class="btn" id="rp-menu-btn" aria-haspopup="true" aria-expanded="false">${icon('download')}Export<span class="rp-caret">▾</span></button>
    <div class="rp-menu-pop" role="menu"><div class="rp-menu-h">Excel (.xlsx)</div><button role="menuitem" data-rp-export="xlsx:visual"><b>With charts</b><small>Styled summary, charts and tables</small></button><button role="menuitem" data-rp-export="xlsx:data"><b>Data only</b><small>Plain tables, ready to filter and sum</small></button>
    <div class="rp-menu-h">PDF</div><button role="menuitem" data-rp-export="pdf:visual"><b>Visual report</b><small>Numbers, charts and tables to share</small></button><button role="menuitem" data-rp-export="pdf:data"><b>Data only</b><small>Tables of every message</small></button></div></div>
    <button class="btn secondary" data-rp-refresh>${icon('refresh')}Refresh</button>`)+`<div id="rp-root" class="rp-root"></div>`}
function rpMount(){
  if(rp.sender!==sender){rp.sender=sender;rp.data=null;rp.clk=null;rp.clkAt=0;rp.sp=null;rp.spAt=0;rp.camp=null;rp.campId=null;rp.campaign='';rp.list='';rp.msg={page:1,q:'',status:'all',data:null,loading:false,err:'',seq:0};rp.rep={page:1,q:'',data:null,loading:false,err:'',seq:0}}
  const stale=!rp.data||Date.now()-rp.at>45000;
  rpPaint();bindExport();if(stale)rpLoad(!!rp.data)}
function bindExport(){
  const m=$('#rp-menu'),b=$('#rp-menu-btn');if(!m)return;
  b.onclick=e=>{e.stopPropagation();const on=!m.classList.contains('open');m.classList.toggle('open',on);b.setAttribute('aria-expanded',on)};
  m.querySelectorAll('[data-rp-export]').forEach(x=>x.onclick=async()=>{m.classList.remove('open');try{await rpExport(x.dataset.rpExport)}catch(e){toast(e.message)}});
  document.querySelector('[data-rp-refresh]').onclick=()=>{rpLoad();rpClicks(true);rpSpendLoad(true);if(rp.campId)rpOpenCamp(rp.campId);toast('Report updated')}}
document.addEventListener('click',e=>{const m=$('#rp-menu');if(m&&!m.contains(e.target)){m.classList.remove('open');$('#rp-menu-btn')?.setAttribute('aria-expanded','false')}});
document.addEventListener('keydown',e=>{if(e.key==='Escape'){$('#rp-menu')?.classList.remove('open');rpTip(null)}});
async function rpExport(spec){
  const[fmt,kind]=spec.split(':');toast('Preparing your report…');
  const q=rp.campId?new URLSearchParams({days:'all',campaign:rp.campId,format:fmt,kind}):new URLSearchParams(rpQuery({format:fmt,kind}));
  if(sender!=='main')q.set('s',sender);
  const r=await fetch('/api/report/export?'+q.toString());
  if(!r.ok){let m='Could not make the report.';try{m=(await r.json()).error||m}catch{}throw Error(m)}
  const b=await r.blob(),name=((r.headers.get('Content-Disposition')||'').match(/filename="([^"]+)"/)||[])[1]||'verdant-report.'+fmt,a=document.createElement('a');
  a.href=URL.createObjectURL(b);a.download=name;document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(a.href),5000);toast('Downloaded '+name)}

function rpToolbar(){
  const d=rp.data,camps=state.campaigns.filter(c=>c.kind!=='Test').sort((a,b)=>b.id-a.id),lists=[...(state.lists||[])].sort((a,b)=>a.name.localeCompare(b.name));
  const custom=rp.days==='custom';
  return `<div class="rp-bar"><div class="rp-seg" role="group" aria-label="Period">${RP_PERIODS.map(([k,l])=>`<button type="button" data-rp-days="${k}" class="${rp.days===k?'on':''}" aria-pressed="${rp.days===k}">${l}</button>`).join('')}<button type="button" data-rp-days="custom" class="${custom?'on':''}" aria-pressed="${custom}">Custom</button></div>
  <div class="rp-filters"><label class="rp-sel"><span>Campaign</span><select data-rp-camp-filter><option value="">All campaigns</option>${camps.map(c=>`<option value="${c.id}" ${String(rp.campaign)===String(c.id)?'selected':''}>${esc(c.name)}</option>`).join('')}</select></label>
  <label class="rp-sel"><span>List</span><select data-rp-list-filter><option value="">Everyone</option>${lists.map(l=>`<option value="${l.id}" ${String(rp.list)===String(l.id)?'selected':''}>${esc(l.name)}</option>`).join('')}</select></label>
  <label class="rp-switch"><input type="checkbox" data-rp-compare ${rp.compare?'checked':''}>Compare with before</label>
  <label class="rp-switch"><input type="checkbox" data-rp-tests ${rp.tests?'checked':''}>Include tests</label></div></div>
  ${custom?`<div class="rp-custom"><label>From<input type="date" data-rp-from value="${esc(rp.from||(d?d.period.from:''))}"></label><label>To<input type="date" data-rp-to value="${esc(rp.to||(d?d.period.to:''))}"></label><button class="btn soft" data-rp-apply>Show this period</button></div>`:''}
  <div class="rp-range">${d?`<b>${esc(rpRange(d.period))}</b> · ${d.period.days} ${d.period.days===1?'day':'days'}${rp.compare&&d.period.prev?` · compared with ${esc(rpRange(d.period.prev))}`:''}`:'&nbsp;'}${rp.loading&&d?'<span class="rp-spin" aria-label="Updating"></span>':''}</div>`}
function rpTabs(){const d=rp.data,n=d?{messages:d.kpis.cur.targeted,replies:d.kpis.cur.replied,links:d.links.tracked.length}:{};return `<div class="tabs rp-tabs" role="tablist">${RP_TABS.map(([k,l])=>`<button type="button" role="tab" class="tab ${rp.tab===k?'active':''}" aria-selected="${rp.tab===k}" data-rp-tab="${k}">${l}${n[k]?`<span class="conv-count">${rpN(n[k])}</span>`:''}</button>`).join('')}</div>`}
var rpEnter='';const RP_DEFS='<svg class="rp-defs" aria-hidden="true" focusable="false"><defs><linearGradient id="rp-pink-grad" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#ff7cc3"/><stop offset="1" stop-color="#8a5cff"/></linearGradient></defs></svg>';
function rpPaint(){const root=$('#rp-root');if(!root)return;const y=scrollY;rpPin=false;rpTip(null);const ek=rp.tab+'|'+(rp.campId||'');const enter=rpEnter!==ek;rpEnter=ek;root.innerHTML=RP_DEFS+rpToolbar()+rpTabs()+`<div class="rp-body" id="rp-body" ${enter?'data-enter':''}>${rpBody()}</div>`;rpExplain(root);rpBind(root);rpDraw();if(rp.tab==='messages'&&!rp.campId)rpPaintMsgs();if(rp.tab==='replies')rpPaintReplies();if(y)scrollTo({top:y})}
function rpBody(){
  if(rp.err)return `<div class="notice rp-err">${esc(rp.err)} <button class="text-btn" data-rp-retry>Try again</button></div>`;
  if(!rp.data)return rpSkeleton();
  const d=rp.data;
  if(rp.campId&&rp.tab==='campaigns')return rpCampDetail();
  if(!d.has_data&&rp.tab!=='audience'&&!(rp.tab==='spend'&&d.spend&&d.spend.on))return rpNoData(d);
  return {overview:rpOverview,campaigns:rpCampaigns,messages:rpMessages,replies:rpReplies,spend:rpSpendTab,links:rpLinks,audience:rpAudience}[rp.tab](d)}
function rpSkeleton(){return `<div class="rp-kpis">${'<div class="rp-kpi rp-skel"></div>'.repeat(6)}</div><div class="rp-grid2"><div class="rp-skel rp-skel-big"></div><div class="rp-skel rp-skel-big"></div></div>`}
function rpNoData(d){const never=!d.first_send;return empty(never?'Your reports start with your first campaign':'Nothing was sent in this period',never?'Once you send a campaign, you will see who received it, who read it, who replied and who clicked.':'Try a longer period, or clear the campaign and list filters.',never?`<button class="btn" data-nav="campaigns">${icon('plus')}Make a campaign</button>`:`<button class="btn" data-rp-days="all">Show all time</button>`,'reports')}

/* ---------- overview ---------- */
function rpRing(r){const p=Math.max(0,Math.min(1,+r||0)),C=2*Math.PI*21;return `<span class="rp-ring" aria-hidden="true"><svg viewBox="0 0 52 52"><circle class="t" cx="26" cy="26" r="21"/><circle class="v" cx="26" cy="26" r="21" stroke-dasharray="${(C*p).toFixed(1)} ${C.toFixed(1)}"/></svg><b>${Math.round(p*100)}</b></span>`}
/* where each overview card leads: [tab and message filter, tooltip] */
const RP_GO={attempted:['messages|all','See every message'],delivered:['messages|arrived','See the messages that arrived'],read:['messages|read','See the messages that were read'],replied:['replies','See who replied'],clicks:['links','See where the visits came from'],failed:['messages|failed','See the messages that failed and why']};
function rpKpis(d,opts={}){
  const c=d.kpis.cur,p=d.kpis.prev,P=(k)=>p?p[k]:null,src=opts.src||d.clicks_source;
  const defs=[['attempted','Messages sent',c.attempted,null,'handed to WhatsApp',P('attempted'),null],['delivered','Delivered',c.delivered,c.delivery_rate,'of sent',P('delivered'),P('delivery_rate')],
    ['read','Read',c.read,c.read_rate,'of delivered',P('read'),P('read_rate')],['replied','Replied',c.replied,c.reply_rate,'of delivered',P('replied'),P('reply_rate')],
    ['clicks',rpLbl(),c.clicks,c.click_rate,rpGa()&&src==='ga4'?c.clickers+(c.clickers===1?' daily visitor':' daily visitors'):c.clickers+(c.clickers===1?' person':' people'),P('clicks'),P('click_rate')],['failed','Failed',c.failed,c.fail_rate,opts.flat?'of sent':'of numbers tried'+(c.failed_campaigns>1?', in '+c.failed_campaigns+' campaigns':''),P('failed'),P('fail_rate')]];
  return `<div class="rp-kpis">${defs.map(([k,l,v,r,sub,pv,pr])=>{const s=RP_SERIES[k],col=s?s.c:'failed',go=!opts.flat&&RP_GO[k],open=k==='replied'&&opts.flat&&opts.camp,btn=go||open;
    if(k==='clicks'&&src==='none')return `<button type="button" class="rp-kpi rp-kpi-off" style="--k:var(--rp-clicks)" data-rp-tab="links" title="Connect Google Analytics to count link visits"><span class="rp-kpi-l"><i></i>${l}</span><span class="rp-kpi-v">—</span><span class="rp-kpi-s">Not counted yet. Set it up in Links</span><span class="rp-kpi-f"></span></button>`;
    return `<${btn?'button type="button"':'div'} class="rp-kpi ${go&&rp.focus===k?'focus':''} ${btn?'rp-kpi-open':''}" style="--k:var(--rp-${col})" ${open?`data-rp-open="replies" data-rp-open-camp="${opts.camp}" title="See who replied"`:go?`data-rp-go="${go[0]}" data-rp-kpi="${k}" title="${go[1]}"`:''}>
    <span class="rp-kpi-l">${k==='failed'?icon('alert'):'<i></i>'}${l}</span><span class="rp-kpi-mid"><span class="rp-kpi-v">${k==='clicks'&&opts.shared?'~':''}${rpN(v)}</span>${r!=null?rpRing(r):''}</span>
    <span class="rp-kpi-s">${r!=null?`<b>${rpPct(r)}</b> ${esc(sub)}`:esc(sub)}${open?'<em class="rp-kpi-go">See who ›</em>':go?'<em class="rp-kpi-go">Details ›</em>':''}</span>
    <span class="rp-kpi-f">${opts.flat?'':rpDelta(r!=null?r:v,r!=null?pr:pv,r!=null,k==='failed')}${go?rpSpark(k==='failed'?d.daily.map(x=>x.failed):rpDaily(d,k),col):''}</span></${btn?'button':'div'}>`}).join('')}</div>`}
function rpFunnel(k){const top=Math.max(1,k.attempted);
  return `<div class="rp-funnel">${[['Sent',k.attempted,null,'sent',''],['Delivered',k.delivered,k.delivery_rate,'delivered','of sent'],['Read',k.read,k.read_rate,'read','of delivered'],['Replied',k.replied,k.reply_rate,'replied','of delivered']].map(([n,v,r,c,b])=>
    `<div class="rp-fun" data-tip="${esc(n)}: ${rpN(v)}${r!=null?' ('+rpPct(r)+' '+b+')':''}"><span>${n}</span><div class="rp-track"><i style="width:${v?Math.max(1.2,v/top*100):0}%;background:var(--rp-${c})"></i></div><b>${rpN(v)}</b><em>${r==null?'':rpPct(r)+' '+b}</em></div>`).join('')}</div>`}
function rpOutcome(k){
  const parts=[['Read',k.read,'read'],['Delivered, not read',k.delivered-k.read,'delivered'],['On the way',k.on_the_way,'sent'],['Failed attempts',k.failed_messages,'failed'],['Waiting or skipped',k.pending+k.skipped+k.unclear,'other']].filter(p=>p[1]>0),tot=parts.reduce((a,p)=>a+p[1],0)||1;
  return `<div class="rp-seg-bar" role="img" aria-label="${esc(parts.map(p=>p[0]+' '+p[1]).join(', '))}">${parts.map(([n,v,c])=>`<i style="flex:${v};background:var(--rp-${c})" data-tip="${esc(n)}: ${rpN(v)} (${rpPct(v/tot)})">${v/tot>=.12?`<span>${rpPct(v/tot)}</span>`:''}</i>`).join('')}</div>
  <ul class="rp-legend-list">${parts.map(([n,v,c])=>`<li><i style="background:var(--rp-${c})"></i><span>${c==='failed'?icon('alert'):''}${n}</span><b>${rpN(v)}</b></li>`).join('')}</ul>`}
function rpFailures(d,all){
  const f=d.failures;if(!f.length)return `<div class="rp-good">${icon('check')}<div><b>No delivery problems</b><small>Everything that was sent reached WhatsApp without errors.</small></div></div>`;
  const top=f[0].count;return `<ul class="rp-fails">${f.slice(0,all?20:4).map(x=>`<li><div class="rp-fail-h"><span>${icon('alert')}${esc(x.title)}</span><b>${rpN(x.count)}</b></div><div class="rp-track red"><i style="width:${Math.max(3,x.count/top*100)}%"></i></div>${x.advice?`<p>${esc(x.advice)}</p>`:''}</li>`).join('')}</ul>${!all&&f.length>4?`<p class="hint">and ${f.length-4} more kinds of problem</p>`:''}`}
function rpHeat(d){
  const hm=d.heatmap,m=rp.heat,col=m==='read'?'read':m==='sent'?'delivered':'replied';
  const val=(w,h)=>m==='read'?(hm.delivered[w][h]>=5?hm.read[w][h]/hm.delivered[w][h]:null):m==='sent'?hm.attempted[w][h]:hm.replied[w][h];
  let max=0;for(let w=0;w<7;w++)for(let h=0;h<24;h++){const v=val(w,h);if(v!=null&&v>max)max=v}max=max||1;
  const tip=(w,h)=>{const sent=hm.attempted[w][h],del=hm.delivered[w][h],rd=hm.read[w][h],rep=hm.replied[w][h];const head=`${RP_DAYS[w]} ${rpHour(h)}`;if(!sent)return head+'\nNothing sent';return m==='read'?(del>=5?`${head}\n${rpPct(rd/del)} of ${del} delivered were read`:`${head}\n${sent} sent, too few to tell`):m==='sent'?`${head}\n${sent} sent`:`${head}\n${rep} replies after ${del} delivered`};
  const rows=RP_DAYS.map((n,w)=>`<div class="rp-hrow"><span>${n}</span>${Array.from({length:24},(_,h)=>{const v=val(w,h);return `<i class="rp-cell ${v==null||!v?'none':''}" style="${v?`--a:${Math.round(12+88*v/max)}%;--c:var(--rp-${col})`:''}" data-tip="${esc(tip(w,h))}"></i>`}).join('')}</div>`).join('');
  const names=['Mondays','Tuesdays','Wednesdays','Thursdays','Fridays','Saturdays','Sundays'];
  return `<div class="rp-heat-top"><div class="rp-pills" role="group" aria-label="What to colour by">${[['read','Read rate'],['sent','Messages sent'],['replied','Replies']].map(([k,l])=>`<button type="button" data-rp-heat="${k}" class="${m===k?'on':''}" aria-pressed="${m===k}">${l}</button>`).join('')}</div></div>
  <div class="rp-heat"><div class="rp-hhead"><span></span>${Array.from({length:24},(_,h)=>`<em>${h%3===0?String(h).padStart(2,'0'):''}</em>`).join('')}</div>${rows}</div>
  <p class="hint">${m==='read'?'Share of delivered messages that were read, by the day and hour they were sent. Needs at least 5 delivered to colour a slot.':m==='sent'?'How many messages went out at each day and hour.':'Replies within 7 days, by the day and hour the message was sent.'}</p>
  ${d.best.slots.length?`<div class="rp-best"><b>Best times</b>${d.best.slots.map(s=>`<span class="rp-chip">${names[s.day]} ${rpHour(s.hour)} · ${rpPct(s.rate)} read</span>`).join('')}</div>`:''}`}
function rpInsights(d){const i=d.insights;if(!i.length)return `<p class="hint">Send a few more messages and Verdant will point out what stands out.</p>`;
  return `<ul class="rp-insights">${i.map(x=>`<li class="${x.tone}">${icon(x.tone==='good'?'check':x.tone==='warn'?'alert':'info')}<span>${esc(x.text)}</span></li>`).join('')}</ul>`}
function rpTopCamps(d){const l=[...d.campaigns].filter(c=>c.attempted).sort((a,b)=>b.attempted-a.attempted).slice(0,6);if(!l.length)return '<p class="hint">No campaigns in this period.</p>';
  return `<ul class="rp-rank">${l.map(c=>`<li><button type="button" data-rp-camp="${c.id}"><span class="rp-rank-n">${esc(c.name)}</span><div class="rp-track"><i style="width:${c.read_rate?Math.max(2,c.read_rate*100):0}%;background:var(--rp-read)"></i></div><span class="rp-rank-v"><b>${rpPct(c.read_rate)}</b> read<small>${rpN(c.attempted)} sent</small></span></button></li>`).join('')}</ul>`}
function rpMainChartCard(d,id,title,sub,legend){return `<section class="panel rp-card rp-span"><div class="rp-card-h"><div><h2>${title}</h2><p class="rp-sub">${sub}</p></div><div class="rp-keys">${legend}</div></div><div class="rp-chart" id="${id}" data-chart="${id}"></div></section>`}
function rpOverview(d){
  const gran=d.period.granularity==='week'?'one point per week':'one point per day';
  const keys=Object.entries(RP_SERIES).filter(([k])=>k!=='clicks'||d.clicks_source!=='none').map(([k,s])=>`<button type="button" class="rp-key ${rp.vis.has(k)?'on':''}" data-rp-vis="${k}" style="--k:var(--rp-${s.c})" aria-pressed="${rp.vis.has(k)}"><i></i>${s.name}</button>`).join('')+(rp.compare&&d.prev_daily.length?`<span class="rp-key-note"><i class="prev" style="border-color:var(--rp-${RP_SERIES[rp.focus].c})"></i>${RP_SERIES[rp.focus].name}, before</span>`:'');
  return rpKpis(d)+(d.spend&&d.spend.on?rpSpendHero(d):'')+`<div class="rp-grid rp-g-main">${rpMainChartCard(d,'rp-main','Messages over time',`Click a number above to compare it with the previous period · ${gran}`,keys)}
  <section class="panel rp-card"><div class="rp-card-h"><h2>What stands out</h2></div>${rpInsights(d)}</section></div>
  <div class="rp-grid rp-g3"><section class="panel rp-card"><div class="rp-card-h"><h2>From sent to replied</h2></div>${rpFunnel(d.kpis.cur)}</section>
  <section class="panel rp-card"><div class="rp-card-h"><h2>Where your messages are now</h2></div>${rpOutcome(d.kpis.cur)}</section>
  <section class="panel rp-card"><div class="rp-card-h"><h2>Delivery problems</h2>${d.failures.length?`<button class="text-btn" data-rp-tab="messages" data-rp-status="failed">See them</button>`:''}</div>${rpFailures(d)}</section></div>
  <div class="rp-grid rp-g-main"><section class="panel rp-card"><div class="rp-card-h"><h2>Best times to send</h2></div>${rpHeat(d)}</section>
  <section class="panel rp-card"><div class="rp-card-h"><h2>Top campaigns</h2><button class="text-btn" data-rp-tab="campaigns">All campaigns</button></div>${rpTopCamps(d)}</section></div>`}

/* ---------- plain-language explanations (shown as (i) buttons and on hover) ---------- */
const RP_HELP={
 'Messages sent':['Messages sent','How many messages Verdant gave to WhatsApp to deliver in this period. A message counts once per person, even if it has not arrived yet.'],
 'Delivered':['Delivered','Messages that arrived on the person’s phone. The percentage is out of the messages sent.'],
 'Read':['Read','Messages the person opened. WhatsApp only tells us this for people who have read receipts switched on, so the real number is a little higher. The percentage is out of delivered messages.'],
 'Replied':['Replied','People who wrote back within 7 days of getting your message. The percentage is out of delivered messages.'],
 'Link clicks':['Link clicks','How many times someone tapped a link in your messages. One person can tap more than once, so this can be higher than the number of people.'],
 'Link visits':['Link visits','Visits (Google Analytics "sessions") to the pages your campaigns link to, by people who arrived directly or from WhatsApp. One person can make several visits, and the number under it counts each person once per day, so it is not the same as a website’s count of unique visitors. Your own test visits are included, and Google can be up to a day late.'],
 'Failed':['Failed','Different phone numbers WhatsApp could not deliver to, for example a number that is not on WhatsApp. A number that failed again when you retried a campaign is counted once, and one that a later message reached is not counted. “Delivery problems” explains each reason.'],
 'Messages over time':['Messages over time','One point per day (or per week for long periods). Move over the chart to see exact numbers. Use the names above it to show or hide a line, or tap a number in the row above to compare it with the period before.'],
 'What stands out':['What stands out','Things Verdant noticed in your numbers, such as a campaign that did much better or worse than usual.'],
 'From sent to replied':['From sent to replied','How many messages made it to each step. The shorter a bar gets, the more people dropped off there.'],
 'Where your messages are now':['Where your messages are now','The latest status of every message. Read and Delivered are good. “On the way” means WhatsApp has not confirmed it yet.'],
 'Where the messages are now':['Where the messages are now','The latest status of every message in this campaign. Read and Delivered are good. “On the way” means WhatsApp has not confirmed it yet.'],
 'Delivery problems':['Delivery problems','Phone numbers that did not get the message, grouped by reason with advice on how to fix each kind. A number is counted once, by its newest failure.'],
 'Best times to send':['Best times to send','Each square is one day and hour. The darker it is, the better messages sent then did. Use it to choose when to send your next campaign.'],
 'Top campaigns':['Top campaigns','The campaigns with the most messages sent, and the share of delivered messages that were read.'],
 'Campaigns':['Campaigns','One row per campaign. Click a row to open its own numbers, timeline and links. Click a column name to sort by it.'],
 'Lists':['Lists','How each contact list responds. A person who is on several lists counts in each of them.'],
 'Every message':['Every message','One row per person and message. Search by name, number or campaign, or pick a status.'],
 'Who responded':['Who responded','The people who replied to this campaign or clicked its links.'],
 'People worth a follow-up':['People worth a follow-up','People who replied or clicked a link in this period. They are the warmest contacts for a personal message.'],
 'Spent on messages':['Spent on messages','What Meta charged for your WhatsApp messages in this period. Only template messages (marketing, utility, authentication) cost money. Replies sent inside the 24-hour window after a customer writes to you are free.'],
 'Estimated cost of this campaign':['Estimated cost','Meta bills per message, not per campaign, so this is an estimate: the campaign’s delivered messages at the average price of a paid message.'],
 'Spent per day':['Spent per day','Each bar is one day (or one week for long periods), split by the kind of message. Meta reports about a day late, so the newest bar can still grow.'],
 'Where the money went':['Where the money went','The same spending split by message type. Marketing messages (offers and announcements) are the most expensive.'],
 'Estimated cost per campaign':['Estimated cost per campaign','Meta does not bill per campaign. Each figure is the campaign’s delivered messages at the average price of a paid message in this period. Plain-text messages are free.'],
 'Est. cost':['Estimated cost','An estimate: delivered messages at the average price of a paid message. Plain-text campaigns are free.'],
 'Where visitors came from':['Where visitors came from','Which website or app sent people to your page, for example a WhatsApp link or a search.'],
 'Top pages':['Top pages','The pages people opened most after tapping a link in your messages.'],
 'Visits':['Visits','Times the page was opened after a WhatsApp message.'],
 'Clicks':['Clicks','Times a link in the message was tapped.'],
 'Last sent':['Last sent','When the most recent message of this campaign went out.'],
 'Compare with before':['Compare with before','Shows how this period differs from the one just before it, which has the same number of days. Up and down arrows appear on every number.'],
 'Include tests':['Include tests','Adds the test messages you send to yourself. Leave this off to keep your real numbers clean.']};
const RP_CATHELP={MARKETING:'Offers, promotions and announcements sent with a marketing template. This is the most expensive kind of message.',UTILITY:'Order updates, reminders and other useful notices sent with a utility template.',AUTHENTICATION:'One-time codes and sign-in messages.',SERVICE:'Replies inside the 24-hour window after a customer writes to you. Free, up to Meta’s monthly allowance.',OTHER:'Charges Meta did not file under one of the usual message types.'};
const rpHelp=t=>`<button type="button" class="rp-help" data-tip="${esc(t[1])}" data-tip-title="${esc(t[0])}" aria-label="What is “${esc(t[0])}”?">i</button>`;
function rpExplain(root){
  root.querySelectorAll('.rp-card-h h2,.rp-hero-l').forEach(h=>{const t=RP_HELP[h.textContent.trim()];if(t&&!h.querySelector('.rp-help'))h.insertAdjacentHTML('beforeend',rpHelp(t))});
  root.querySelectorAll('.rp-kpi').forEach(k=>{const l=k.querySelector('.rp-kpi-l'),t=l&&RP_HELP[l.textContent.trim()];if(t){k.dataset.tip=t[1];k.dataset.tipTitle=t[0];l.insertAdjacentHTML('beforeend','<em class="rp-i" aria-hidden="true">i</em>')}});
  root.querySelectorAll('.rp-table th button').forEach(b=>{const t=RP_HELP[b.textContent.replace(/[▲▼]/g,'').trim()];if(t){b.dataset.tip=t[1];b.dataset.tipTitle=t[0]}});
  root.querySelectorAll('.rp-switch').forEach(b=>{const t=RP_HELP[b.textContent.trim()];if(t){b.dataset.tip=t[1];b.dataset.tipTitle=t[0]}})}

/* ---------- money spent on messages ---------- */
const rpMoney=v=>v==null?'—':(v<0?'−':'')+'$'+Math.abs(v).toLocaleString('en-US',{minimumFractionDigits:2,maximumFractionDigits:2});
const rpMoneyAxis=v=>v>=1000?'$'+(v/1000).toFixed(v%1000?1:0)+'k':v>=10||Number.isInteger(v)?'$'+Math.round(v):'$'+v.toFixed(2);
const rpFree=c=>!c.template||c.template==='free text';
const rpCost=c=>rpFree(c)?'Free':c.cost==null?'—':rpMoney(c.cost);
function rpSpendDelta(cur,prev){if(!rp.compare||prev==null)return '';if(!prev)return cur?'<span class="rp-delta flat">new spending</span>':'';const r=Math.round((cur-prev)/prev*100);return r?`<span class="rp-delta flat" data-tip="Compared with the previous period (${esc(rpMoney(prev))})">${r>0?'▲':'▼'} ${r>0?'+':'−'}${Math.abs(r)}%</span>`:'<span class="rp-delta flat">no change</span>'}
/* Ask the server to read Meta's billing figures (at most every 10 minutes), then reload the report if anything new came in. */
async function rpSpendLoad(force){
  if(!force&&rp.spAt&&Date.now()-rp.spAt<600000)return;
  rp.spAt=Date.now();
  try{const r=await api('report/spend'+(force?'?force=1':''));rp.sp=r;if(r.synced)await rpLoad(true);else if(page==='reports')rpPaint()}
  catch(e){rp.sp={ready:true,error:e.message};if(page==='reports')rpPaint()}}
function rpSpendHero(d,full){
  const g=d.spend,c=g.cur,est=g.scope==='campaign';
  const stats=est?'':[['Paid messages',rpN(c.paid_volume),'Messages Meta charged for: marketing, utility and authentication templates.'],['Average per paid message',c.avg_paid==null?'—':rpMoney(c.avg_paid),'Total spent divided by the number of paid messages. Handy for guessing what your next campaign will cost.'],['Free service replies',rpN(c.service_volume),'Replies inside the 24-hour window after a customer writes to you. They cost nothing, up to Meta’s monthly allowance.']].map(([l,v,t])=>`<div class="rp-st" data-tip-title="${esc(l)}" data-tip="${esc(t)}"><b>${v}</b><span>${l}</span></div>`).join('');
  return `<section class="rp-hero${full?' full':''}"><div class="rp-hero-main"><span class="rp-hero-l">${est?'Estimated cost of this campaign':'Spent on messages'}</span><div class="rp-hero-v">${est?'~':''}${rpMoney(c.total)}</div><div class="rp-hero-s">${esc(rpRange(d.period))}${est?'':rpSpendDelta(c.total,g.prev&&g.prev.total)}</div></div>
  ${stats?`<div class="rp-hero-stats">${stats}</div>`:''}${!est&&g.series.length>1?`<div class="rp-hero-spark" aria-hidden="true">${rpSpark(g.series.map(x=>x.cost),'spend')}</div>`:''}${full?'':`<button type="button" class="text-btn rp-hero-go" data-rp-tab="spend">See the breakdown →</button>`}</section>`}
function rpSpendStatus(){
  const sp=rp.sp;if(!sp)return `<span class="rp-spin"></span> Checking Meta…`;
  if(!sp.ready)return 'Connect WhatsApp in Settings to see what you spend on messages.';
  if(sp.error)return `<span class="rp-warn-i">${icon('alert')}</span> Could not update from Meta: ${esc(sp.error)} <button type="button" class="text-btn" data-rp-spendretry>Try again</button>`;
  return sp.last_sync?`Updated from Meta ${esc(rpAt(sp.last_sync))}. Meta reports about a day late. <button type="button" class="text-btn" data-rp-spendretry>Update now</button>`:'Meta has not been read yet.'}
function rpSpendTab(d){
  const g=d.spend;
  if(!g||!g.on)return `<section class="panel rp-card rp-state">${icon('info')}<h2>${rp.sp&&rp.sp.ready===false?'Connect WhatsApp to see your spending':'No spending to show yet'}</h2><p>${rp.sp&&rp.sp.ready===false?'Once your WhatsApp number is connected, Verdant reads what Meta charged you for messages and shows it here, in the exports, and per campaign.':'Meta has not reported any charges yet. Messages are billed about a day after they are sent, and replies inside the 24-hour window are free.'}</p><p class="rp-sub">${rpSpendStatus()}</p></section>`;
  const c=g.cur,est=g.scope==='campaign',tot=c.total||1;
  const cats=c.by_category.map(x=>{const k=x.category.toLowerCase(),free=x.category==='SERVICE'&&!x.cost;return `<li data-tip-title="${esc(x.label)}" data-tip="${esc(RP_CATHELP[x.category]||'')}"><i style="background:var(--rp-${k})"></i><span>${esc(x.label)}<small>${rpN(x.volume)} ${x.volume===1?'message':'messages'}</small></span><div class="rp-track"><i style="width:${free?0:Math.max(2,x.share*100)}%;background:var(--rp-${k})"></i></div><b>${free?'Free':rpMoney(x.cost)}</b></li>`}).join('');
  const camps=[...d.campaigns].filter(x=>x.attempted).sort((a,b)=>(b.cost||0)-(a.cost||0)),maxc=Math.max(.0001,...camps.map(x=>x.cost||0));
  const keys=[['marketing','Marketing templates'],['utility','Utility templates'],['authentication','Other paid']].map(([c,n])=>`<span class="rp-key on static" style="--k:var(--rp-${c})"><i></i>${n}</span>`).join('');
  return rpSpendHero(d,true)+(g.note?`<p class="hint rp-note">${esc(g.note)}</p>`:'')+
   (est?'':`<div class="rp-grid rp-g-main">${rpMainChartCard(d,'rp-spend','Spent per day',`${d.period.granularity==='week'?'One bar per week':'One bar per day'} · hover to see the split`,keys)}
   <section class="panel rp-card"><div class="rp-card-h"><h2>Where the money went</h2></div><ul class="rp-cats">${cats||'<li class="hint">Nothing was billed in this period.</li>'}</ul></section></div>
   <section class="panel rp-card flush"><div class="rp-card-h pad"><div><h2>Estimated cost per campaign</h2><p class="rp-sub">Meta bills per message, so each figure is an estimate. Click a campaign for its own numbers.</p></div></div>
   ${camps.length?`<div class="table-wrap"><table class="rp-table"><thead><tr><th>Campaign</th><th class="num">Delivered</th><th class="num">Share of spending</th><th class="num">Estimated cost</th></tr></thead><tbody>${camps.map(x=>`<tr class="rp-row" data-rp-camp="${x.id}" tabindex="0" role="link" aria-label="Open ${esc(x.name)}"><td class="title-cell"><b>${esc(x.name)}</b><small>${esc(x.template||'Free text')} · ${esc(x.audience)}</small></td><td class="num">${rpN(x.delivered)}</td><td class="num">${rpFree(x)?'—':`<span class="rp-rate"><i style="width:${x.cost?Math.max(3,x.cost/maxc*100):0}%;background:var(--rp-spend)"></i><b>${c.total?rpPct((x.cost||0)/tot):'–'}</b></span>`}</td><td class="num"><b>${rpCost(x)}</b></td></tr>`).join('')}</tbody></table></div>`:'<div class="rp-pad">No campaigns sent in this period.</div>'}</section>`)+
   `<p class="hint rp-spend-status">${rpSpendStatus()}</p>`}
function rpCampCost(x){
  const g=rp.data&&rp.data.spend;if(!g||!g.on||!x.spend)return '';const sp=x.spend;
  const msg=!sp.paid?'This campaign sent plain text, which costs nothing inside the 24-hour customer window.':sp.estimate==null?'Verdant needs a little more billing data from Meta before it can estimate this.':`${rpN(sp.delivered)} delivered at about ${rpMoney(sp.avg)} per paid message. Meta bills per message, not per campaign, so this is an estimate.`;
  return `<section class="rp-hero rp-hero-camp"><div class="rp-hero-main"><span class="rp-hero-l">Estimated cost of this campaign</span><div class="rp-hero-v">${!sp.paid?'Free':sp.estimate==null?'—':'~'+rpMoney(sp.estimate)}</div></div><p class="rp-hero-note">${esc(msg)}</p></section>`}

/* ---------- campaigns ---------- */
const rpNn=n=>n==null?'—':rpN(n);
const RP_COLS=[['name','Campaign','l'],['attempted','Sent','r'],['delivery_rate','Delivered','b'],['read_rate','Read','b'],['replied','Replied','r'],['clicks','Clicks','r'],['failed','Failed','r'],['cost','Est. cost','r'],['last','Last sent','r']];
function rpCampRows(d){const q=plainText(rp.cq);let l=d.campaigns.filter(c=>!q||plainText(c.name+' '+c.template+' '+c.audience).includes(q));const{key,dir}=rp.sort;
  return l.sort((a,b)=>{const x=a[key]??-1,y=b[key]??-1;return(typeof x==='string'?x.localeCompare(y):x-y)*dir})}
function rpCampaigns(d){
  const rows=rpCampRows(d);
  return `<section class="panel rp-card flush"><div class="rp-card-h pad"><div><h2>Campaigns</h2><p class="rp-sub">Click a campaign to see its own numbers, timeline and links.</p></div><label class="search rp-csearch">${icon('search')}<input type="search" id="rp-cq" value="${esc(rp.cq)}" placeholder="Search campaigns" autocomplete="off" aria-label="Search campaigns"></label></div>
  ${rows.length?`<div class="table-wrap"><table class="rp-table"><thead><tr>${RP_COLS.filter(([k])=>(k!=='clicks'||d.clicks_source!=='none')&&(k!=='cost'||(d.spend&&d.spend.on))).map(([k,l,a])=>`<th class="${a==='l'?'':'num'} ${rp.sort.key===k?'sorted':''}"><button type="button" data-rp-sort="${k}">${k==='clicks'&&rpGa()?'Visits':l}${rp.sort.key===k?(rp.sort.dir>0?' ▲':' ▼'):''}</button></th>`).join('')}</tr></thead><tbody>${rows.map(c=>
    `<tr class="rp-row" data-rp-camp="${c.id}" tabindex="0" role="link" aria-label="Open ${esc(c.name)}"><td class="title-cell"><b>${esc(c.name)}</b><small>${esc(c.template||'Free text')} · ${esc(c.audience)}${c.repeat&&c.repeat!=='once'?' · repeats '+esc(c.repeat):''}</small></td><td class="num">${rpN(c.attempted)}</td>
    <td class="num">${rpRateBar(c.delivery_rate,'delivered')}</td><td class="num">${rpRateBar(c.read_rate,'read')}</td><td class="num">${rpN(c.replied)}</td>${d.clicks_source!=='none'?`<td class="num" ${c.clicks_shared?'title="An estimate: another campaign '+(rpGa()?'linked to the same page within two weeks':'sent the same template that week')+'"':''}>${c.clicks_shared?'~':''}${rpN(c.clicks)}</td>`:''}<td class="num ${c.failed?'rp-bad':''}">${rpN(c.failed)}</td>${d.spend&&d.spend.on?`<td class="num" data-tip="An estimate: Meta bills per message, not per campaign. This is the delivered messages at the average price of a paid message.">${rpCost(c)}</td>`:''}<td class="num rp-when">${esc(rpAt(c.last))}</td></tr>`).join('')}</tbody></table></div>`:`<div class="rp-pad">${rp.cq?'No campaign matches this search.':'No campaigns in this period.'}</div>`}</section>
  ${d.lists.length?`<section class="panel rp-card flush"><div class="rp-card-h pad"><div><h2>Lists</h2><p class="rp-sub">How each list responds. A person on several lists counts in each.</p></div></div><div class="table-wrap"><table class="rp-table"><thead><tr><th>List</th><th class="num">Sent</th><th class="num">Delivered</th><th class="num">Read</th><th class="num">Replied</th>${d.clicks_source==='own'?'<th class="num">Clicks</th>':''}<th class="num">Failed</th></tr></thead><tbody>${d.lists.map(l=>`<tr><td class="title-cell"><b>${esc(l.name)}</b></td><td class="num">${rpN(l.attempted)}</td><td class="num">${rpRateBar(l.delivery_rate,'delivered')}</td><td class="num">${rpRateBar(l.read_rate,'read')}</td><td class="num">${rpN(l.replied)}</td>${d.clicks_source==='own'?`<td class="num">${rpN(l.clicks)}</td>`:''}<td class="num ${l.failed?'rp-bad':''}">${rpN(l.failed)}</td></tr>`).join('')}</tbody></table></div></section>`:''}`}
function rpRateBar(r,c){return `<span class="rp-rate"><i style="width:${r?Math.max(3,r*100):0}%;background:var(--rp-${c})"></i><b>${rpPct(r)}</b></span>`}
function rpCampDetail(){
  const back=`<button class="chip-btn rp-back" data-rp-back>${icon('back')}All campaigns</button>`;
  if(rp.campErr)return back+`<div class="notice rp-err">${esc(rp.campErr)}</div>`;
  if(!rp.camp)return back+rpSkeleton();
  const x=rp.camp,c=x.campaign,k=x.kpis,live=rpCamp(c.id);
  return `<div class="rp-detail-h">${back}</div><div class="rp-title"><div><h2>${esc(c.name)}</h2><p>${esc(c.template)} · for ${esc(c.audience)}${c.repeat&&c.repeat!=='once'?' · repeats '+esc(c.repeat):''}</p></div><div class="rp-title-r">${badge(c.status)}<span class="hint">${c.first_send?'First message '+esc(rpAt(c.first_send)):'Nothing sent yet'}${c.last_send&&c.last_send!==c.first_send?' · last '+esc(rpAt(c.last_send)):''}</span></div></div>
  ${rpKpis({kpis:{cur:k,prev:null},daily:[]},{flat:true,camp:c.id,src:x.clicks_source,shared:!!((x.meta&&x.meta.shared)||(x.ga4&&x.clicks_source==='ga4'&&x.ga4.shared))})}
  ${rpCampCost(x)}
  <div class="rp-grid rp-g-main">${rpMainChartCard(x,'rp-camp','This campaign over time',`${x.timeline.unit==='hour'?'Per hour':'Per day'} · hover to see exact numbers`,['sent','read','replied','clicks'].filter(s=>s!=='clicks'||(x.clicks_source!=='none'&&!x.timeline.clicks_hidden)).map(s=>`<span class="rp-key on static" style="--k:var(--rp-${s==='sent'?'sent':s==='read'?'read':s==='replied'?'replied':'clicks'})"><i></i>${s==='sent'?'Sent':s==='read'?'Read':s==='replied'?'Replied':rpLbl()}</span>`).join(''))}
  <section class="panel rp-card"><div class="rp-card-h"><h2>From sent to replied</h2></div>${rpFunnel(k)}<div class="rp-gap"></div><div class="rp-card-h"><h2>Where the messages are now</h2></div>${rpOutcome(k)}</section></div>
  ${k.read>0&&!x.timeline.points.some(p=>p.read)?'<p class="hint rp-note">Read times are recorded from now on, so older messages show only their final status.</p>':''}
  <div class="rp-grid rp-g2"><section class="panel rp-card"><div class="rp-card-h"><h2>Delivery problems</h2></div>${rpFailures({failures:x.failures},true)}</section>
  <section class="panel rp-card"><div class="rp-card-h"><h2>Who responded</h2></div>${x.responders.length?`<ul class="rp-people">${x.responders.map(p=>`<li><span class="rp-av">${esc((p.name||'#')[0].toUpperCase())}</span><div><b>${esc(p.name||'(no name)')}</b><small>${esc(p.phone)}</small></div><span class="rp-p-tags">${p.replied?`<em class="rp-tag reply">${icon('reply')}Replied</em>`:''}${p.clicks?`<em class="rp-tag click">${icon('link')}${p.clicks} click${p.clicks>1?'s':''}</em>`:''}</span></li>`).join('')}</ul>`:'<p class="hint">Nobody has replied or clicked yet.</p>'}</section></div>
  ${x.ga4&&x.ga4.on?`<section class="panel rp-card flush"><div class="rp-card-h pad"><div><h2>Where this message sends people</h2><p class="rp-sub">${x.ga4.found?'Visits to these pages are counted by Google Analytics'+(x.ga4.shared?'. An estimate, because another campaign linked to the same page within two weeks':'')+'.':'Verdant could not find a web address in this message, so it cannot match visits to it.'}</p></div></div>${x.ga4.pages.length?`<div class="rp-pad"><ul class="rp-people">${x.ga4.pages.map(u=>`<li><span class="rp-av">${icon('link')}</span><div><b class="rp-url">${esc(u)}</b></div></li>`).join('')}</ul></div>`:''}</section>`:''}
  ${x.meta&&x.meta.on&&x.meta.buttons.length?`<section class="panel rp-card flush"><div class="rp-card-h pad"><div><h2>Buttons in this message</h2><p class="rp-sub">Counted by Meta${x.meta.shared?'. An estimate, because another campaign sent the same template that week':''}.</p></div></div>${rpButtonTable(x.meta.buttons)}</section>`:''}
  ${x.links.length?`<section class="panel rp-card flush"><div class="rp-card-h pad"><h2>Links in this campaign</h2></div>${rpLinkTable(x.links)}</section>`:''}
  ${x.runs.length>1?`<section class="panel rp-card flush"><div class="rp-card-h pad"><div><h2>Each send</h2><p class="rp-sub">This campaign repeats, so every round is listed.</p></div></div><div class="table-wrap"><table class="rp-table"><thead><tr><th>Sent on</th><th class="num">Sent</th><th class="num">Delivered</th><th class="num">Read</th><th class="num">Replied</th><th class="num">Clicks</th><th class="num">Failed</th></tr></thead><tbody>${x.runs.map(r=>`<tr><td>${esc(rpAt(r.run))}</td><td class="num">${rpN(r.attempted)}</td><td class="num">${rpN(r.delivered)}</td><td class="num">${rpN(r.read)}</td><td class="num">${rpN(r.replied)}</td><td class="num">${rpNn(r.clicks)}</td><td class="num ${r.failed?'rp-bad':''}">${rpN(r.failed)}</td></tr>`).join('')}</tbody></table></div></section>`:''}
  <div class="rp-actions-row"><button class="btn secondary" data-rp-copy="${c.id}">Copy this campaign</button><span class="hint">Use the Export menu above to download this campaign as Excel or PDF.</span></div>`}

/* ---------- messages ---------- */
function rpMessages(d){const k=d.kpis.cur,n={all:k.targeted,arrived:k.delivered,read:k.read,delivered:k.delivered-k.read,sent:k.on_the_way,failed:k.failed_messages,pending:k.pending,other:k.skipped+k.unclear};
  return `<section class="panel rp-card flush"><div class="rp-card-h pad rp-msg-h"><div><h2>Every message</h2><p class="rp-sub">Search by name, number or campaign.</p></div><label class="search rp-csearch">${icon('search')}<input type="search" id="rp-mq" value="${esc(rp.msg.q)}" placeholder="Search messages" autocomplete="off" aria-label="Search messages"></label></div>
  <div class="rp-pills rp-status" role="group" aria-label="Status">${[['all','All'],['arrived','Delivered or read'],['read','Read'],['delivered','Delivered, not read'],['sent','Sent'],['failed','Failed'],['pending','Waiting'],['other','Skipped']].filter(([s])=>s==='all'||n[s]).map(([s,l])=>`<button type="button" data-rp-msgstatus="${s}" class="${rp.msg.status===s?'on':''}" aria-pressed="${rp.msg.status===s}">${l}<span>${rpN(n[s])}</span></button>`).join('')}</div>
  <div id="rp-msgs"></div></section>`}
function rpPaintMsgs(){const box=$('#rp-msgs');if(!box||rp.tab!=='messages')return;const m=rp.msg;
  if(m.err){box.innerHTML=`<div class="notice rp-err">${esc(m.err)}</div>`;return}
  if(!m.data){box.innerHTML='<div class="rp-pad"><span class="rp-spin"></span> Loading messages…</div>';return}
  const r=m.data,from=(r.page-1)*r.size+1;
  box.innerHTML=r.rows.length?`<div class="table-wrap ${m.loading?'rp-busy':''}"><table class="rp-table"><thead><tr><th>Person</th><th>Campaign</th><th>Status</th><th>Sent</th><th class="num">Response</th></tr></thead><tbody>${r.rows.map(x=>`<tr><td class="title-cell"><span class="rp-av">${esc((x.name||'#')[0].toUpperCase())}</span><span class="rp-who"><b>${esc(x.name||'(no name)')}</b><small>${esc(x.phone)}</small></span></td><td><button class="text-btn rp-linkish" data-rp-camp="${x.campaign}">${esc(x.campaign_name)}</button></td><td>${rpBadge(x.status)}${x.reason?`<div class="hint rp-reason">${esc(x.reason)}</div>`:''}</td><td class="rp-when">${esc(rpAt(x.created))}</td><td class="num">${x.replied?`<em class="rp-tag reply">${icon('reply')}Replied</em>`:''}${x.clicks?`<em class="rp-tag click">${icon('link')}${x.clicks}</em>`:''}</td></tr>`).join('')}</tbody></table></div>
  <div class="rp-pager"><span>${rpN(from)}–${rpN(from+r.rows.length-1)} of ${rpN(r.total)}</span><div><button class="chip-btn" data-rp-page="${r.page-1}" ${r.page<=1?'disabled':''}>← Previous</button><span class="rp-pg">Page ${r.page} of ${r.pages}</span><button class="chip-btn" data-rp-page="${r.page+1}" ${r.page>=r.pages?'disabled':''}>Next →</button></div></div>`
  :`<div class="rp-pad">${m.q||m.status!=='all'?'No message matches this search.':'No messages in this period.'}</div>`;
  box.querySelectorAll('[data-rp-page]').forEach(b=>b.onclick=()=>{m.page=+b.dataset.rpPage;rpLoadMsgs()});
  box.querySelectorAll('[data-rp-camp]').forEach(b=>b.onclick=()=>rpOpenCamp(+b.dataset.rpCamp))}

/* ---------- replies: everyone who wrote back, with what they wrote ---------- */
async function rpLoadReplies(){const m=rp.rep,my=++m.seq;m.loading=true;m.err='';rpPaintReplies();
  try{const d=await api('report/replies?'+rpQuery({page:m.page,size:25,q:m.q}));if(my!==m.seq)return;m.data=d;m.page=d.page}catch(e){if(my!==m.seq)return;m.err=e.message}
  m.loading=false;rpPaintReplies()}
function rpAfter(min){return min<1?'within a minute':min<60?min+' min after':min<1440?Math.round(min/60)+' h after':Math.round(min/1440)+' d after'}
function rpReplies(d){return `<section class="panel rp-card flush"><div class="rp-card-h pad rp-msg-h"><div><h2>People who replied</h2><p class="rp-sub">Everyone who wrote back within 7 days of a delivered message. Use the Campaign filter above to see one campaign. <span id="rp-rsum"></span></p></div><label class="search rp-csearch">${icon('search')}<input type="search" id="rp-rq" value="${esc(rp.rep.q)}" placeholder="Search replies" autocomplete="off" aria-label="Search replies"></label></div><div id="rp-reps"></div></section>`}
function rpPaintReplies(){const box=$('#rp-reps');if(!box||rp.tab!=='replies')return;const m=rp.rep;
  if(m.err){box.innerHTML=`<div class="notice rp-err">${esc(m.err)}</div>`;return}
  if(!m.data){box.innerHTML='<div class="rp-pad"><span class="rp-spin"></span> Loading replies…</div>';return}
  const r=m.data,from=(r.page-1)*r.size+1,sum=$('#rp-rsum');if(sum)sum.textContent=`${rpN(r.total)} ${r.total===1?'reply':'replies'} from ${rpN(r.people)} ${r.people===1?'person':'people'}.`;
  box.innerHTML=r.rows.length?`<div class="table-wrap ${m.loading?'rp-busy':''}"><table class="rp-table"><thead><tr><th>Person</th><th>Campaign</th><th>What they wrote</th><th>Replied</th><th>Contact</th><th></th></tr></thead><tbody>${r.rows.map(x=>`<tr><td class="title-cell"><span class="rp-av">${esc((x.name||'#')[0].toUpperCase())}</span><span class="rp-who"><b>${esc(x.name||'(no name)')}</b><small>${esc(x.phone)}</small></span></td><td><button class="text-btn rp-linkish" data-rp-camp="${x.campaign}">${esc(x.campaign_name)}</button><div class="hint rp-reason">Sent ${esc(rpAt(x.sent_at))}</div></td><td class="rp-said">${x.text?esc(x.text):`<span class="hint">(${esc(x.kind||'message')})</span>`}</td><td class="rp-when">${esc(rpAt(x.replied_at))}<div class="hint rp-reason">${esc(rpAfter(x.after_minutes))}</div></td><td>${badge(x.contact_status)}</td><td><button class="chip-btn" data-rp-chat="${esc(x.phone)}">Open chat</button></td></tr>`).join('')}</tbody></table></div>
  <div class="rp-pager"><span>${rpN(from)}–${rpN(from+r.rows.length-1)} of ${rpN(r.total)}</span><div><button class="chip-btn" data-rp-rpage="${r.page-1}" ${r.page<=1?'disabled':''}>← Previous</button><span class="rp-pg">Page ${r.page} of ${r.pages}</span><button class="chip-btn" data-rp-rpage="${r.page+1}" ${r.page>=r.pages?'disabled':''}>Next →</button></div></div>`
  :`<div class="rp-pad">${m.q?'No reply matches this search.':'Nobody has replied in this period.'}</div>`;
  box.querySelectorAll('[data-rp-rpage]').forEach(b=>b.onclick=()=>{m.page=+b.dataset.rpRpage;rpLoadReplies()});
  box.querySelectorAll('[data-rp-camp]').forEach(b=>b.onclick=()=>rpOpenCamp(+b.dataset.rpCamp));
  box.querySelectorAll('[data-rp-chat]').forEach(b=>b.onclick=()=>{go('conversations');openChat(b.dataset.rpChat)})}

/* ---------- links ---------- */
function rpLinkTable(rows){return `<div class="table-wrap"><table class="rp-table"><thead><tr><th>Link</th><th class="num">Messages with it</th><th class="num">Clicked by</th><th class="num">Click rate</th><th class="num">Total clicks</th></tr></thead><tbody>${rows.map(t=>`<tr><td class="title-cell"><b>${esc(t.label||'Link in the text')}</b><small class="rp-url">${esc(t.url)}</small>${t.campaign_name?`<small>${esc(t.campaign_name)}</small>`:''}</td><td class="num">${rpN(t.sent)}</td><td class="num">${rpN(t.clickers)}</td><td class="num">${rpRateBar(t.rate,'clicks')}</td><td class="num"><b>${rpN(t.clicks)}</b></td></tr>`).join('')}</tbody></table></div>`}
function rpButtonTable(rows){return `<div class="table-wrap"><table class="rp-table"><thead><tr><th>Button</th><th>What it does</th><th class="num">Taps</th><th class="num">People</th></tr></thead><tbody>${rows.map(b=>`<tr><td class="title-cell"><b>${esc(b.label)}</b>${b.template?`<small>${esc(b.template)}</small>`:''}</td><td>${b.kind==='link'?'Opens a link':'Quick reply'}</td><td class="num"><b>${rpN(b.clicks)}</b></td><td class="num">${b.kind==='link'?rpN(b.people||b.unique||b.url):'—'}</td></tr>`).join('')}</tbody></table></div>`}
function rpTemplateTable(rows){return `<div class="table-wrap"><table class="rp-table"><thead><tr><th>Template</th><th class="num">Sent</th><th class="num">Delivered</th><th class="num">Link taps</th><th class="num">Click rate</th><th class="num">Quick replies</th></tr></thead><tbody>${rows.map(t=>`<tr><td class="title-cell"><b>${esc(t.name)}</b></td><td class="num">${rpN(t.sent)}</td><td class="num">${rpN(t.delivered)}</td><td class="num"><b>${rpN(t.clicks)}</b></td><td class="num">${rpRateBar(t.rate,'clicks')}</td><td class="num">${rpN(t.taps)}</td></tr>`).join('')}</tbody></table></div>`}
function rpPageTable(rows){return `<div class="table-wrap"><table class="rp-table"><thead><tr><th>Page</th><th>Campaigns linking to it</th><th class="num">Visits</th><th class="num">People</th></tr></thead><tbody>${rows.map(x=>`<tr><td class="title-cell"><b class="rp-url">${esc(x.page)}</b></td><td>${x.campaigns.length?esc(x.campaigns.join(', ')):'<span class="hint">Not linked from a campaign</span>'}</td><td class="num"><b>${rpN(x.visits)}</b></td><td class="num">${rpN(x.people)}</td></tr>`).join('')}</tbody></table></div>`}
function rpSourceTable(rows){return `<div class="table-wrap"><table class="rp-table"><thead><tr><th>Where visitors came from</th><th>Medium</th><th class="num">Visits</th><th>Counted above</th></tr></thead><tbody>${rows.map(x=>`<tr><td class="title-cell"><b>${esc(x.source)}</b></td><td>${esc(x.medium)}</td><td class="num">${rpN(x.visits)}</td><td>${x.counted?'Yes':'<span class="hint">No</span>'}</td></tr>`).join('')}</tbody></table></div>`}
function rpLinks(d){
  const L=d.links,g=L.ga4||{},clk=rp.clk,legacy=L.tracked.length?`<section class="panel rp-card flush"><div class="rp-card-h pad"><div><h2>Links counted by Verdant earlier</h2><p class="rp-sub">These went through this computer.</p></div></div>${rpLinkTable(L.tracked)}</section>`:'';
  const how=`<section class="panel rp-card"><div class="rp-card-h"><h2>How this works</h2></div><ol class="rp-how"><li><b>Your website does the counting.</b> The link in your message goes straight to your website, so it keeps working when this computer is off. Google Analytics, which is already on your website, records each visit.</li>
  <li><b>Visits, not taps.</b> Verdant counts visits to your pages by people who arrived directly or from WhatsApp. A tap that never finishes loading the page, visitors who decline cookies and your own test visits are not counted exactly.</li>
  <li><b>Per page, per day.</b> Google says how many people opened each page, not who they were. Verdant gives each campaign the visits of the page its message links to, and marks it <i>~</i> when another campaign linked to the same page within two weeks.</li>
  <li><b>Up to a day late.</b> Google can take several hours to report the latest visits. Verdant reads them again every 30 minutes while this computer is on, and keeps its own copy of the history.</li></ol></section>`;
  if(!g.on){
    return `<section class="panel rp-card rp-setup"><div class="rp-setup-ic">${icon('link')}</div><div><h2>Count link visits with Google Analytics</h2><p>Your catalogue website already reports its visits to Google Analytics. Verdant can read those numbers and show them for each campaign here. Nothing goes through this computer, so the links work even when it is off.</p>
    <ul class="rp-bul"><li>Read-only: Verdant can look at the numbers but cannot change anything in Google Analytics.</li><li>It needs your <b>Property ID</b> and a <b>key file</b> from Google. You do this once for each WhatsApp number.</li><li>Visits your website already recorded show up straight away, for the last 90 days.</li></ul>
    ${g.error||(clk&&clk.error)?`<div class="rp-warn">${icon('alert')}<span>${esc(g.error||clk.error)}</span></div>`:''}<button class="btn" data-rp-ga4>Connect Google Analytics</button></div></section>${legacy}${how}`}
  const t=g.totals||{visits:0,people:0,other:0},pr=g.prev,cur=d.kpis.cur;
  const tiles=[['Link visits',t.visits,pr?pr.visits:null,'visits that came from your links'],['People',t.people,pr?pr.people:null,'counted once for each day they visited'],['Visit rate',rpPct(cur.delivered?t.people/cur.delivered:null),null,'of delivered messages'],['Other visits',t.other,pr?pr.other:null,'from Google, social media… not counted']];
  const state_=`Google Analytics property ${esc(g.property)}${g.since?` · connected ${esc(rpLong(g.since))}`:''}${g.last_sync?` · updated ${esc(rpAt(g.last_sync))}`:''}${g.scope==='campaign'?' · showing the pages linked from the chosen campaign':''}${g.note?' · '+esc(g.note):''}`;
  return `${g.error?`<div class="notice rp-err">Google Analytics did not give the latest numbers: ${esc(g.error)} <button class="text-btn" data-rp-clkretry>Check again</button></div>`:''}
  <p class="hint rp-state">${state_} · <button class="text-btn" data-rp-ga4off>Disconnect</button></p>
  <div class="rp-kpis rp-k4">${tiles.map(([l,v,pv,s])=>`<div class="rp-kpi static" style="--k:var(--rp-clicks)"><span class="rp-kpi-l"><i></i>${l}</span><span class="rp-kpi-v">${typeof v==='number'?rpN(v):v}</span><span class="rp-kpi-s">${s}</span>${pv!=null&&typeof v==='number'?`<span class="rp-kpi-f">${rpDelta(v,pv,false,false)}</span>`:''}</div>`).join('')}</div>
  ${g.pages.length?`<div class="rp-grid rp-g-main">${rpMainChartCard(d,'rp-links','Visits over time','Link visits per '+(d.period.granularity==='week'?'week':'day')+' · Google counts by your website’s time zone',`<span class="rp-key on static" style="--k:var(--rp-clicks)"><i></i>Link visits</span>`)}
  <section class="panel rp-card"><div class="rp-card-h"><h2>Top pages</h2></div><ul class="rp-people">${g.pages.slice(0,6).map(x=>`<li><span class="rp-av">${icon('link')}</span><div><b class="rp-url">${esc(x.page)}</b><small>${x.campaigns.length?esc(x.campaigns.join(', ')):'Not linked from a campaign'}</small></div><span class="rp-p-tags"><em class="rp-tag click">${rpN(x.visits)}</em></span></li>`).join('')}</ul></section></div>
  <section class="panel rp-card flush"><div class="rp-card-h pad"><div><h2>By page</h2><p class="rp-sub">Visits that landed on each page in this period.</p></div></div>${rpPageTable(g.pages)}</section>
  <section class="panel rp-card flush"><div class="rp-card-h pad"><div><h2>Where visitors came from</h2><p class="rp-sub">Only direct visits and visits from WhatsApp are counted as coming from your messages.</p></div></div>${rpSourceTable(g.sources)}</section>`
  :`<section class="panel rp-card rp-empty-links"><div class="empty-icon">${icon('link')}</div><h3>No visits from your links in this period yet</h3><p>Google can take up to a day to report visits. ${g.sources.length?'Visits from other sources are listed below.':'Try a longer period, or open one of your catalogue links yourself to test it.'}</p></section>${g.sources.length?`<section class="panel rp-card flush"><div class="rp-card-h pad"><h2>Where visitors came from</h2></div>${rpSourceTable(g.sources)}</section>`:''}`}
  ${legacy}${how}`}

/* ---------- audience ---------- */
function rpAudience(d){
  const a=d.audience,tot=a.total||1,keys=[['new','New contacts','delivered'],['inbound','Messages received','replied'],['left','Opted out','clicks']];
  return `<div class="rp-kpis rp-k4">${[['People on your list',a.total,'in total','delivered'],['Can be messaged',a.opted_in,rpPct(a.opted_in/tot)+' of your list','read'],['New in this period',a.new,'added to your list','delivered'],['Opted out',a.left,'in this period','clicks']].map(([l,v,s,col])=>`<div class="rp-kpi static" style="--k:var(--rp-${col})"><span class="rp-kpi-l"><i></i>${l}</span><span class="rp-kpi-v">${rpN(v)}</span><span class="rp-kpi-s">${s}</span></div>`).join('')}</div>
  <div class="rp-grid rp-g-main">${rpMainChartCard(d,'rp-aud','Audience and conversations',`New contacts, opt-outs and messages from customers per ${d.period.granularity==='week'?'week':'day'}`,keys.map(([k,l,c])=>`<button type="button" class="rp-key ${rp.audVis.has(k)?'on':''}" data-rp-aud="${k}" style="--k:var(--rp-${c})" aria-pressed="${rp.audVis.has(k)}"><i></i>${l}</button>`).join(''))}
  <section class="panel rp-card"><div class="rp-card-h"><h2>Who you can message</h2></div><div class="rp-seg-bar" role="img" aria-label="Opted in ${a.opted_in}, waiting ${a.pending}, opted out ${a.opted_out}">${[['Opted in',a.opted_in,'read'],['Waiting for consent',a.pending,'sent'],['Opted out',a.opted_out,'failed']].filter(p=>p[1]).map(([n,v,c])=>`<i style="flex:${v};background:var(--rp-${c})" data-tip="${n}: ${rpN(v)} (${rpPct(v/tot)})">${v/tot>=.12?`<span>${rpPct(v/tot)}</span>`:''}</i>`).join('')}</div>
  <ul class="rp-legend-list">${[['Opted in (can be messaged)',a.opted_in,'read'],['Waiting for consent',a.pending,'sent'],['Opted out',a.opted_out,'failed']].map(([n,v,c])=>`<li><i style="background:var(--rp-${c})"></i><span>${n}</span><b>${rpN(v)}</b></li>`).join('')}</ul>
  <p class="hint">${rpN(a.inbound)} messages came in from ${rpN(a.talkers)} different people during this period.</p></section></div>
  ${d.engaged.length?`<section class="panel rp-card flush"><div class="rp-card-h pad"><div><h2>People worth a follow-up</h2><p class="rp-sub">Replied or clicked a link in this period.</p></div></div><div class="table-wrap"><table class="rp-table"><thead><tr><th>Person</th><th class="num">Replies</th><th class="num">Link clicks</th><th class="num">Campaigns</th><th class="num">Last message</th></tr></thead><tbody>${d.engaged.map(p=>`<tr><td class="title-cell"><span class="rp-av">${esc((p.name||'#')[0].toUpperCase())}</span><span class="rp-who"><b>${esc(p.name||'(no name)')}</b><small>${esc(p.phone)}</small></span></td><td class="num">${rpN(p.replied)}</td><td class="num">${rpN(p.clicks)}</td><td class="num">${rpN(p.campaigns)}</td><td class="num rp-when">${esc(rpAt(p.last))}</td></tr>`).join('')}</tbody></table></div></section>`:''}`}

/* ---------- drawing and events ---------- */
function rpDraw(){
  const d=rp.data;if(!d)return;
  const lab=d.daily.map(x=>rpShort(x.date)),tip=d.daily.map(x=>(d.period.granularity==='week'?'Week of ':'')+rpLong(x.date));
  const main=$('#rp-main');
  if(main&&rp.tab==='overview'){
    const s=[...rp.vis].filter(k=>RP_SERIES[k]&&(k!=='clicks'||d.clicks_source!=='none')).map(k=>({key:k,name:RP_SERIES[k].name,c:RP_SERIES[k].c,vals:rpDaily(d,k)}));
    if(rp.compare&&d.prev_daily.length){const f=RP_SERIES[rp.focus],pv=d.prev_daily.map(x=>x[rp.focus]);s.push({key:'prev',name:f.name+', before',c:f.c,vals:pv,prev:true})}
    if(s.length===1&&!s[0].prev)s[0].area=true;rpLine(main,{labels:lab,tips:tip,series:s.length?s:[{key:'attempted',name:'Sent',c:'sent',vals:rpDaily(d,'attempted')}],label:'Messages over time'})}
  const sb=$('#rp-spend');if(sb&&d.spend&&d.spend.on){const m=Object.fromEntries(d.spend.series.map(x=>[x.date,x]));
    rpBars(sb,{labels:lab,tips:tip,fmt:rpMoney,axis:rpMoneyAxis,label:'Spent per day',series:[['marketing','Marketing templates','marketing'],['utility','Utility templates','utility'],['other','Other paid','authentication']].map(([k,n,c])=>({key:k,name:n,c,vals:d.daily.map(x=>(m[x.date]||{})[k]||0)}))})}
  const links=$('#rp-links');if(links)rpLine(links,{labels:lab,tips:tip,series:[{key:'clicks',name:rpLbl(),c:'clicks',vals:rpDaily(d,'clicks'),area:true}],label:rpLbl()+' over time',h:240});
  const aud=$('#rp-aud');if(aud){const m={new:['New contacts','delivered'],inbound:['Messages received','replied'],left:['Opted out','clicks']};
    const s=[...rp.audVis].map(k=>({key:k,name:m[k][0],c:m[k][1],vals:d.audience.daily.map(x=>x[k])}));rpLine(aud,{labels:lab,tips:tip,series:s.length?s:[{key:'new',name:m.new[0],c:m.new[1],vals:d.audience.daily.map(x=>x.new)}],label:'Audience over time'})}
  const camp=$('#rp-camp');if(camp&&rp.camp){const t=rp.camp.timeline,pts=t.points;
    const f=p=>t.unit==='hour'?new Intl.DateTimeFormat('en-GB',{timeZone:'Europe/Tirane',weekday:'short',hour:'2-digit',minute:'2-digit'}).format(new Date(p.at)):rpShort(p.at.slice(0,10));
    const l=p=>t.unit==='hour'?new Intl.DateTimeFormat('en-GB',{timeZone:'Europe/Tirane',hour:'2-digit',minute:'2-digit'}).format(new Date(p.at)):rpShort(p.at.slice(0,10));
    if(pts.length)rpLine(camp,{labels:pts.map(l),tips:pts.map(f),series:[['sent','Sent','sent'],['read','Read','read'],['replied','Replied','replied'],['clicks',rpLbl(),'clicks']].filter(([k])=>k!=='clicks'||(rp.camp.clicks_source!=='none'&&!t.clicks_hidden)).map(([k,n,c])=>({key:k,name:n,c,vals:pts.map(p=>p[k])})),label:'Campaign over time'});else camp.innerHTML='<div class="rp-pad">Nothing sent yet.</div>'}}
function rpSetTab(t,status){rp.tab=t;rpPut('tab',t);rp.campId=null;rp.camp=null;if(t==='messages'){rp.msg.page=1;if(status){rp.msg.status=status}}if(t==='replies')rp.rep.page=1;rpPaint();if(t==='messages')rpLoadMsgs();if(t==='replies')rpLoadReplies()}
function rpBind(root){
  root.querySelectorAll('[data-rp-days]').forEach(b=>b.onclick=()=>{const k=b.dataset.rpDays;if(k==='custom'){rp.days='custom';if(!rp.from&&rp.data){rp.from=rp.data.period.from;rp.to=rp.data.period.to}rpPaint();return}rp.days=k;rp.from=rp.to='';rpPut('days',k);rp.msg.page=1;rp.rep.page=1;rpLoad()});
  root.querySelector('[data-rp-apply]')?.addEventListener('click',()=>{const f=$('[data-rp-from]').value,t=$('[data-rp-to]').value;if(!f)return toast('Choose the first day.');rp.from=f;rp.to=t||f;rp.days='custom';rp.msg.page=1;rp.rep.page=1;rpLoad()});
  root.querySelector('[data-rp-camp-filter]')?.addEventListener('change',e=>{rp.campaign=e.target.value;rp.campId=null;rp.camp=null;rp.msg.page=1;rp.rep.page=1;rpLoad()});
  root.querySelector('[data-rp-list-filter]')?.addEventListener('change',e=>{rp.list=e.target.value;rp.msg.page=1;rp.rep.page=1;rpLoad()});
  root.querySelector('[data-rp-compare]')?.addEventListener('change',e=>{rp.compare=e.target.checked;rpPut('compare',rp.compare?'1':'0');rpPaint()});
  root.querySelector('[data-rp-tests]')?.addEventListener('change',e=>{rp.tests=e.target.checked;rp.msg.page=1;rp.rep.page=1;rpLoad()});
  root.querySelectorAll('[data-rp-ga4]').forEach(b=>b.onclick=rpGa4Connect);
  root.querySelectorAll('[data-rp-ga4off]').forEach(b=>b.onclick=rpGa4Off);
  root.querySelectorAll('[data-rp-clkretry]').forEach(b=>b.onclick=()=>rpClicks(true));
  root.querySelectorAll('[data-rp-spendretry]').forEach(b=>b.onclick=()=>rpSpendLoad(true));
  root.querySelectorAll('.rp-help').forEach(b=>b.onclick=e=>{e.preventDefault();e.stopPropagation();const r=b.getBoundingClientRect();rpPin=true;rpTip(rpTipHtml(b),r.left+r.width/2,r.top)});
  root.querySelectorAll('[data-rp-tab]').forEach(b=>b.onclick=()=>rpSetTab(b.dataset.rpTab,b.dataset.rpStatus));
  root.querySelectorAll('[data-rp-open]').forEach(b=>b.onclick=()=>{rp.focus='replied';rp.vis.add('replied');rp.rep.page=1;rp.rep.q='';
    if(b.dataset.rpOpenCamp){rp.campaign=b.dataset.rpOpenCamp;rp.campId=null;rp.camp=null;rp.tab='replies';rpPut('tab','replies');rpLoad()}else rpSetTab('replies')});
  root.querySelectorAll('[data-rp-go]').forEach(b=>b.onclick=()=>{const [t,st]=b.dataset.rpGo.split('|'),k=b.dataset.rpKpi;if(RP_SERIES[k]){rp.focus=k;rp.vis.add(k)}rp.rep.q='';rp.msg.q='';rpSetTab(t,st)});
  root.querySelectorAll('[data-rp-vis]').forEach(b=>b.onclick=()=>{const k=b.dataset.rpVis;if(rp.vis.has(k)){if(rp.vis.size>1)rp.vis.delete(k)}else rp.vis.add(k);if(!rp.vis.has(rp.focus))rp.focus=[...rp.vis][0];rpPaint()});
  root.querySelectorAll('[data-rp-aud]').forEach(b=>b.onclick=()=>{const k=b.dataset.rpAud;if(rp.audVis.has(k)){if(rp.audVis.size>1)rp.audVis.delete(k)}else rp.audVis.add(k);rpPaint()});
  root.querySelectorAll('[data-rp-heat]').forEach(b=>b.onclick=()=>{rp.heat=b.dataset.rpHeat;rpPaint()});
  root.querySelectorAll('[data-rp-camp]').forEach(b=>{b.onclick=()=>rpOpenCamp(+b.dataset.rpCamp);if(b.tagName==='TR')b.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();rpOpenCamp(+b.dataset.rpCamp)}}});
  root.querySelectorAll('[data-rp-sort]').forEach(b=>b.onclick=()=>{const k=b.dataset.rpSort;rp.sort=rp.sort.key===k?{key:k,dir:-rp.sort.dir}:{key:k,dir:k==='name'?1:-1};rpPaint()});
  root.querySelector('[data-rp-back]')?.addEventListener('click',()=>{rp.campId=null;rp.camp=null;rpPaint()});
  root.querySelector('[data-rp-retry]')?.addEventListener('click',()=>rpLoad());
  root.querySelector('[data-rp-copy]')?.addEventListener('click',e=>{try{copyCampaign(+e.currentTarget.dataset.rpCopy);go('builder')}catch(x){toast(x.message)}});
  root.querySelectorAll('[data-nav]').forEach(b=>b.onclick=()=>go(b.dataset.nav));
  root.querySelectorAll('[data-rp-days="all"]').forEach(b=>b.onclick=()=>{rp.days='all';rpPut('days','all');rpLoad()});
  const cq=$('#rp-cq');if(cq)cq.oninput=()=>{const p=cq.selectionStart;rp.cq=cq.value;rpPaint();const n=$('#rp-cq');n.focus();n.setSelectionRange(p,p)};
  const rq=$('#rp-rq');if(rq){let t;rq.oninput=()=>{clearTimeout(t);t=setTimeout(()=>{rp.rep.q=rq.value;rp.rep.page=1;rpLoadReplies()},300)}}
  const mq=$('#rp-mq');if(mq){let t;mq.oninput=()=>{clearTimeout(t);t=setTimeout(()=>{rp.msg.q=mq.value;rp.msg.page=1;rpLoadMsgs()},300)}}
  root.querySelectorAll('[data-rp-msgstatus]').forEach(b=>b.onclick=()=>{rp.msg.status=b.dataset.rpMsgstatus;rp.msg.page=1;root.querySelectorAll('[data-rp-msgstatus]').forEach(x=>{x.classList.toggle('on',x===b);x.setAttribute('aria-pressed',x===b)});rpLoadMsgs()})}
let rpResize;addEventListener('resize',()=>{clearTimeout(rpResize);rpResize=setTimeout(()=>{if(page==='reports'&&rp.data)rpDraw()},150)});
setInterval(()=>{if(page==='reports'&&$('#rp-root')&&!$('.modal-backdrop')&&document.visibilityState==='visible'&&!rp.loading&&!(document.activeElement&&document.activeElement.matches('input,select')))rpLoad(true)},60000);

document.addEventListener('pointermove',e=>{const c=e.target.closest&&e.target.closest('.rp-card,.rp-kpi,.rp-hero');if(!c)return;const r=c.getBoundingClientRect();c.style.setProperty('--mx',(e.clientX-r.left)+'px');c.style.setProperty('--my',(e.clientY-r.top)+'px')},{passive:true});

/* the cursor light belongs to the card the pointer is on: clear it when the pointer leaves so it is never left stamped on a card */
document.addEventListener('pointerout',e=>{const c=e.target.closest&&e.target.closest('.rp-card,.rp-kpi,.rp-hero');if(c&&!c.contains(e.relatedTarget)){c.style.removeProperty('--mx');c.style.removeProperty('--my')}},{passive:true});
