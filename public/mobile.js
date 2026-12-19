/* Phone polish (see mobile.css): page-change animation and hiding the dock while a field has the keyboard. */
(()=>{
  const phone=matchMedia('(max-width:820px)'),root=document.documentElement;
  const typing=el=>!!el&&el.matches&&el.matches('input:not([type=checkbox]):not([type=radio]):not([type=file]),textarea,select');
  if(typeof window.go==='function'){
    const go=window.go;
    window.go=function(){
      const r=go.apply(this,arguments);
      // animate only the page that go() just drew; later re-renders (template sync, data loads) stay still
      if(phone.matches&&!matchMedia('(prefers-reduced-motion:reduce)').matches)[...(document.querySelector('.app .content')?.children||[])].forEach((el,i)=>el.animate([{opacity:0,transform:'translateY(12px)'},{opacity:1,transform:'none'}],{duration:320,delay:Math.min(i,3)*45,easing:'cubic-bezier(.2,.7,.2,1)',fill:'backwards'}));
      return r;
    };
  }
  // scrolling pill rows open with the selected one in view, not cut off at the edge
  const shorten=()=>document.querySelectorAll('.camp-table .hint:not([data-n])').forEach(h=>{const m=/^(\d+) failed\./.exec(h.textContent.trim());if(m)h.dataset.n=m[1]});
  // chip groups become one "Filter: value" button that opens a bottom sheet
  const label=b=>b.firstChild.textContent.trim(),count=b=>b.querySelector('span')?.textContent||'';
  const filters=()=>document.querySelectorAll('.app .rp-pills').forEach(g=>{
    let f=g.previousElementSibling;
    if(!f||!f.classList.contains('m-filter')){f=document.createElement('button');f.type='button';f.className='m-filter';g.before(f);
      f.onclick=()=>{const scrim=document.createElement('div');scrim.className='dd-scrim';const m=document.createElement('div');m.className='combo-menu dd-sheet';m.setAttribute('role','listbox');
        const close=()=>{scrim.remove();m.remove();root.classList.remove('dd-open')};
        g.querySelectorAll('button').forEach(b=>{const o=document.createElement('button');o.type='button';o.className='combo-opt'+(b.classList.contains('on')?' on':'');o.innerHTML='<span>'+label(b)+'</span><b>'+count(b)+'</b>';o.onclick=()=>{close();b.click()};m.append(o)});
        scrim.onclick=close;document.body.append(scrim,m);root.classList.add('dd-open')}}
    const on=g.querySelector('.on')||g.querySelector('button');
    f.innerHTML='<span>'+(g.getAttribute('aria-label')||'Filter')+'</span><b>'+label(on)+' <i>'+count(on)+'</i></b><svg viewBox="0 0 24 24" aria-hidden="true"><path d="m6 9 6 6 6-6"/></svg>'});
  const center=()=>{filters();shorten();document.querySelectorAll('.contacts-main td.reply-cell:not(.m-none)').forEach(c=>{if(/^\s*(No reply yet)?\s*$/.test(c.textContent))c.classList.add('m-none')});document.querySelectorAll('.app .tabs,.app .rp-tabs,.app .rp-seg,.app .rp-pills').forEach(row=>{const on=row.querySelector('.active,.on');if(on&&row.scrollWidth>row.clientWidth)row.scrollLeft=on.offsetLeft-(row.clientWidth-on.offsetWidth)/2})};
  const host=document.getElementById('app');if(host)new MutationObserver(()=>phone.matches&&requestAnimationFrame(center)).observe(host,{childList:true,subtree:true});
  addEventListener('focusin',e=>{if(phone.matches&&typing(e.target))root.classList.add('m-kb')});
  addEventListener('focusout',()=>setTimeout(()=>{if(!typing(document.activeElement))root.classList.remove('m-kb')},60));
})();
