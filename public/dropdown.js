/* Custom dropdowns. Every <select> in the app is shown as a styled button with a styled menu. The real <select> stays in the page (hidden), so its value,
   its change event and all the code that reads it keep working. Selects added later (the app redraws pages often) are picked up by an observer. */
(()=>{
const menu=document.createElement('div');menu.className='combo-menu dd-menu';menu.hidden=true;menu.setAttribute('role','listbox');document.body.append(menu);
const CHEV='<svg viewBox="0 0 24 24" aria-hidden="true"><path d="m6 9 6 6 6-6"/></svg>',CHECK='<svg viewBox="0 0 24 24" aria-hidden="true"><path d="m5 12.5 4.5 4.5L19 7.5"/></svg>';
const scrim=document.createElement('div');scrim.className='dd-scrim';scrim.hidden=true;document.body.append(scrim);
let cur=null,btn=null,act=-1,typed='',typedAt=0;
const esc=t=>String(t).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const paint=s=>{const b=s._dd;if(!b)return;const o=s.options[s.selectedIndex],t=o?o.text:'',l=b.firstChild;if(l.textContent!==t)l.textContent=t;if(b.disabled!==s.disabled)b.disabled=s.disabled;
  const a=s.getAttribute('aria-label');if(a&&b.getAttribute('aria-label')!==a)b.setAttribute('aria-label',a);b.classList.toggle('dd-empty',!t)};
function close(focus){if(!cur)return;menu.hidden=true;scrim.hidden=true;document.documentElement.classList.remove('dd-open');btn.setAttribute('aria-expanded','false');if(focus)btn.focus();cur=btn=null;act=-1}
const opts=()=>[...menu.querySelectorAll('.combo-opt:not(.dd-off)')];
function mark(i,scroll=true){const o=opts();if(!o.length)return;act=Math.max(0,Math.min(o.length-1,i));o.forEach((x,k)=>x.classList.toggle('on',k===act));if(scroll)o[act].scrollIntoView({block:'nearest'})}
function place(){
  // On phones the list is a bottom sheet (styled in mobile.css); on larger screens it opens under the button.
  if(phoneUI.screen.matches){menu.classList.add('dd-sheet');for(const k of ['minWidth','left','top','bottom','maxHeight'])menu.style[k]='';scrim.hidden=false;document.documentElement.classList.add('dd-open');return}
  menu.classList.remove('dd-sheet');
  const r=btn.getBoundingClientRect(),below=innerHeight-r.bottom-14,above=r.top-14,h=Math.min(300,menu.scrollHeight+14),up=below<h&&above>below;
  menu.style.minWidth=r.width+'px';menu.style.left=Math.max(8,Math.min(r.left,innerWidth-menu.offsetWidth-8))+'px';menu.style.maxHeight=Math.max(120,Math.min(300,up?above:below))+'px';
  menu.style.top=up?'auto':(r.bottom+6)+'px';menu.style.bottom=up?(innerHeight-r.top+6)+'px':'auto'}
function open(s,b){close();cur=s;btn=b;paint(s);let html='',i=0;
  const one=o=>{const on=o.index===s.selectedIndex,off=o.disabled;return `<div class="combo-opt${off?' dd-off':''}" role="option" data-i="${o.index}" aria-selected="${on}"><span>${esc(o.text)}</span>${on?CHECK:''}</div>`};
  for(const c of s.children){if(c.tagName==='OPTGROUP'){html+=`<div class="dd-group">${esc(c.label)}</div>`+[...c.children].map(one).join('')}else if(c.tagName==='OPTION')html+=one(c)}
  menu.innerHTML=html||'<div class="combo-empty">Nothing to choose</div>';menu.hidden=false;b.setAttribute('aria-expanded','true');place();
  const o=opts();mark(Math.max(0,o.findIndex(x=>+x.dataset.i===s.selectedIndex)))}
function choose(i){const s=cur;if(!s||!s.options[i]||s.options[i].disabled)return;const changed=s.selectedIndex!==i;s.selectedIndex=i;close(true);paint(s);if(changed){s.dispatchEvent(new Event('input',{bubbles:true}));s.dispatchEvent(new Event('change',{bubbles:true}))}}
menu.addEventListener('pointerdown',e=>e.preventDefault());
menu.addEventListener('click',e=>{const o=e.target.closest('.combo-opt');if(o&&!o.classList.contains('dd-off'))choose(+o.dataset.i)});
menu.addEventListener('pointermove',e=>{const o=e.target.closest('.combo-opt:not(.dd-off)');if(o)mark(opts().indexOf(o),false)});
document.addEventListener('pointerdown',e=>{if(cur&&!menu.contains(e.target)&&!btn.contains(e.target))close()},true);
addEventListener('resize',()=>{if(!phoneUI.screen.matches)close()});
scrim.addEventListener('pointerdown',e=>{e.preventDefault();close()});
addEventListener('scroll',e=>{if(cur&&!phoneUI.screen.matches&&!menu.contains(e.target))close()},true);
function keys(e,s,b){const isOpen=cur===s;
  if(!isOpen){if(['ArrowDown','ArrowUp','Enter',' '].includes(e.key)){e.preventDefault();open(s,b)}return}
  if(e.key==='Escape'){e.preventDefault();e.stopPropagation();close(true)}
  else if(e.key==='ArrowDown'){e.preventDefault();mark(act+1)}else if(e.key==='ArrowUp'){e.preventDefault();mark(act-1)}
  else if(e.key==='Home'){e.preventDefault();mark(0)}else if(e.key==='End'){e.preventDefault();mark(1e9)}
  else if(e.key==='Enter'||e.key===' '){e.preventDefault();const o=opts()[act];if(o)choose(+o.dataset.i)}
  else if(e.key==='Tab')close();
  else if(e.key.length===1&&!e.ctrlKey&&!e.metaKey){const now=Date.now();typed=(now-typedAt>700?'':typed)+e.key.toLowerCase();typedAt=now;const o=opts(),k=o.findIndex(x=>x.textContent.trim().toLowerCase().startsWith(typed));if(k>=0)mark(k)}}
function enhance(s){if(s._dd||s.multiple||s.size>1||s.hasAttribute('data-native'))return;
  const b=document.createElement('button');b.type='button';b.className='dd-btn';b.setAttribute('aria-haspopup','listbox');b.setAttribute('aria-expanded','false');b.innerHTML='<span></span>'+CHEV;
  s._dd=b;s.classList.add('dd-native');s.tabIndex=-1;s.after(b);paint(s);
  b.onclick=()=>cur===s?close():open(s,b);b.onkeydown=e=>keys(e,s,b);s.addEventListener('change',repaint)}
let queued=false;
function sweep(){
  queued=false;
  document.querySelectorAll('select').forEach(s=>{enhance(s);paint(s)});
  if(cur&&!document.contains(btn))close()
}
const observer=new MutationObserver(()=>{if(!queued){queued=true;requestAnimationFrame(sweep)}});
function adapt(){
  close();
  observer.disconnect();
  observer.observe(document.body,{childList:true,subtree:true,attributes:true,attributeFilter:['disabled','selected','label'],characterData:true});
  sweep();
}
function repaint(e){paint(e.currentTarget)}
phoneUI.screen.addEventListener('change',adapt);
adapt();
})();
