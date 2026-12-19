/* Phone polish (see mobile.css): page-change animation and hiding the dock while a field has the keyboard. */
(()=>{
  const phone=matchMedia('(max-width:820px)'),root=document.documentElement;
  const typing=el=>!!el&&el.matches&&el.matches('input:not([type=checkbox]):not([type=radio]):not([type=file]),textarea,select');
  if(typeof window.go==='function'){
    const go=window.go;let t;
    window.go=function(){
      const r=go.apply(this,arguments);
      if(phone.matches&&!matchMedia('(prefers-reduced-motion:reduce)').matches){root.classList.remove('m-nav');void root.offsetWidth;root.classList.add('m-nav');clearTimeout(t);t=setTimeout(()=>root.classList.remove('m-nav'),520)}
      return r;
    };
  }
  addEventListener('focusin',e=>{if(phone.matches&&typing(e.target))root.classList.add('m-kb')});
  addEventListener('focusout',()=>setTimeout(()=>{if(!typing(document.activeElement))root.classList.remove('m-kb')},60));
})();
