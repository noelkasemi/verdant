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
  const center=()=>{shorten();document.querySelectorAll('.contacts-main td.reply-cell:not(.m-none)').forEach(c=>{if(/^\s*(No reply yet)?\s*$/.test(c.textContent))c.classList.add('m-none')});document.querySelectorAll('.app .tabs,.app .rp-tabs,.app .rp-seg,.app .rp-pills').forEach(row=>{const on=row.querySelector('.active,.on');if(on&&row.scrollWidth>row.clientWidth)row.scrollLeft=on.offsetLeft-(row.clientWidth-on.offsetWidth)/2})};
  const host=document.getElementById('app');if(host)new MutationObserver(()=>phone.matches&&requestAnimationFrame(center)).observe(host,{childList:true,subtree:true});
  addEventListener('focusin',e=>{if(phone.matches&&typing(e.target))root.classList.add('m-kb')});
  addEventListener('focusout',()=>setTimeout(()=>{if(!typing(document.activeElement))root.classList.remove('m-kb')},60));
})();
