/* Phone controls use the existing buttons as their source of truth, including
   the current selection, event handlers and all report periods. */
(()=>{
  const phone=phoneUI.screen, host=document.getElementById('app');
  const make=(tag,cls,text)=>{
    const el=document.createElement(tag);
    if(cls) el.className=cls;
    if(text!=null) el.textContent=text;
    if(tag==='button') el.type='button';
    return el;
  };
  const groups=[
    ['.toolbar .tabs:has([data-filter])','Status','filter'],
    ['.tabs:has([data-run-tab])','Import results','run'],
    ['.rp-tabs','Report','report'],
    ['.rp-seg','Period','period'],
    ['.rp-pills:has([data-rp-heat])','Show','heat'],
    ['.rp-status','Message status','status'],
    ['.mobile-records thead tr:has([data-rp-sort])','Sort by','sort']
  ];
  const label=b=>[...b.childNodes].map(n=>n.textContent.trim()).filter(Boolean).join(' ');
  const current=g=>g.querySelector('button.active,button.on,th.sorted button,th.sorted button,button[aria-pressed=true]')||g.querySelector('button');
  function choose(group,title,key){
    const dialog=make('dialog','m-options'), head=make('header'), close=make('button','','Close');
    dialog.setAttribute('aria-label',title);
    head.append(make('h2','',title),close);
    dialog.append(head);
    close.onclick=()=>dialog.close();
    dialog.onclick=e=>{if(e.target===dialog&&e.clientY<dialog.getBoundingClientRect().top)dialog.close()};
    dialog.onclose=()=>dialog.remove();
    const selected=current(group);
    group.querySelectorAll('button').forEach(button=>{
      const option=make('button','m-option',label(button));
      option.disabled=button.disabled;
      option.setAttribute('aria-pressed',button===selected);
      option.onclick=()=>{
        dialog.close();
        // An incoming update can replace the underlying list while the sheet
        // is open. Resolve the same action against the current rendering.
        const selector=groups.find(entry=>entry[2]===key)[0];
        const action=Object.keys(button.dataset).find(k=>/^(filter|rp|run)/.test(k));
        const live=group.isConnected?button:[...host.querySelectorAll(selector+' button')]
          .find(b=>action&&b.dataset[action]===button.dataset[action]);
        const top=live?.closest('.rp-heat-top')?.getBoundingClientRect().top;
        live?.click();
        if(key==='status'&&live){
          // Message results are replaced in place, without rebuilding the toolbar.
          const pill=live.closest('.rp-status');
          pill.previousElementSibling.querySelector('b').textContent=label(current(pill));
        }
        if(top!=null){
          const anchor=host.querySelector('.rp-heat-top');
          if(anchor)window.scrollBy(0,anchor.getBoundingClientRect().top-top);
        }
        requestAnimationFrame(()=>host.querySelector('[data-picker="'+key+'"]')?.focus({preventScroll:true}));
      };
      dialog.append(option);
    });
    document.body.append(dialog);
    dialog.showModal();
    const active=dialog.querySelector('[aria-pressed=true]');
    active?.focus({preventScroll:true});
    active?.scrollIntoView({block:'nearest'});
  }
  function picker(group,title,key){
    const selected=current(group);
    if(!selected)return;
    const button=make('button','m-picker');
    button.dataset.picker=key;
    button.setAttribute('aria-haspopup','dialog');
    button.append(make('span','',title),make('b','',label(selected)));
    button.onclick=()=>choose(group,title,key);
    const target=key==='sort'?group.closest('.table-wrap'):group;
    target.before(button);
    group.classList.add('m-source');
  }

  // Six hours per page, with a dedicated day column. Start on the strongest
  // time slot and retain the user's position when they switch measures.
  let hourStart;
  const hour=h=>String(h).padStart(2,'0');
  function hours(grid){
    let start=hourStart??Math.floor((rp.data?.best?.slots?.[0]?.hour??9)/6)*6;
    const nav=make('div','m-hours'), range=make('strong'), prev=make('button'), next=make('button');
    range.setAttribute('aria-live','polite');
    prev.setAttribute('aria-label','Previous six hours');
    next.setAttribute('aria-label','Next six hours');
    nav.append(prev,range,next);
    grid.before(nav);
    const rows=[...grid.children];
    const paint=delta=>{
      start=(start+delta+24)%24;
      if(delta)hourStart=start;
      range.textContent=hour(start)+':00 – '+hour(start+5)+':59';
      rows.forEach(row=>[...row.children].slice(1).forEach((cell,h)=>{
        cell.classList.toggle('m-off',h<start||h>=start+6);
        if(cell.matches('em'))cell.textContent=hour(h);
      }));
      rpTip(null);
    };
    prev.onclick=()=>paint(-6);
    next.onclick=()=>paint(6);
    let touch;
    grid.ontouchstart=e=>{touch=e.touches.length===1?e.touches[0]:null};
    grid.ontouchend=e=>{
      if(!touch)return;
      const dx=e.changedTouches[0].clientX-touch.clientX,dy=e.changedTouches[0].clientY-touch.clientY;
      if(Math.abs(dx)>Math.max(40,Math.abs(dy)*1.5)){
        if(e.cancelable)e.preventDefault();
        paint(dx<0?6:-6);
      }
      touch=null;
    };
    grid.querySelectorAll('.rp-cell').forEach(cell=>{
      cell.setAttribute('aria-label',cell.dataset.tip);
      cell.tabIndex=0;
      cell.onfocus=()=>{
        if(!cell.matches(':focus-visible'))return;
        const r=cell.getBoundingClientRect();
        rpTip(rpTipHtml(cell),r.left+r.width/2,r.top);
      };
      cell.onblur=()=>rpTip(null);
    });
    paint(0);
  }

  const originals=new WeakMap();
  function contact(row){
    const name=row.querySelector('.title-cell'),phone=row.querySelector('.col-phone').textContent;
    const meta=name.querySelector('.inline-meta');
    const checkbox=row.querySelector('[data-sel]');
    originals.set(row,[name.firstChild.textContent,meta.textContent,checkbox.getAttribute('aria-label')]);
    if(!/[\p{L}\p{N}]/u.test(name.firstChild.textContent)||name.firstChild.textContent==='(no name)'){
      name.firstChild.textContent=phone;
      checkbox.setAttribute('aria-label','Select '+phone);
      meta.textContent=meta.textContent.slice(phone.length).replace(/^ · replied /,'Replied ');
    }else meta.textContent=meta.textContent.replace(' · replied ','\nReplied ');
  }

  // Process only new subtrees. Rendering a picker must never queue a repaint
  // of every report or move the scroll position while someone is reading.
  function enhance(node){
    const each=(sel,fn)=>{
      if(node.matches(sel))fn(node);
      node.querySelectorAll(sel).forEach(fn);
    };
    for(const [selector,title,key] of groups)
      each(selector,group=>{if(!group.classList.contains('m-source'))picker(group,title,key)});
    each('.rp-heat',hours);
    each('.toolbar #search',input=>{
      input.dataset.placeholder=input.placeholder;
      input.placeholder=input.closest('.contacts-main')?'Search contacts':'Search campaigns';
    });
    each('.topbar .lim-n small',label=>{
      if(label.previousElementSibling?.textContent==='∞')return;
      label.dataset.long=label.textContent;
      label.textContent='slots left';
    });
    each('.app',app=>{if(app.dataset.page!=='reports')hourStart=undefined});
    each('.camp-table .hint:not([data-long])',hint=>{
      const n=/^(\d+) failed\./.exec(hint.textContent);
      if(n){
        hint.dataset.long=hint.textContent;
        hint.textContent=n[1]+' failed to send';
      }
    });
    each('.contacts-main tbody tr',contact);
    each('.conv-tabs [data-conv-tab=sent]:not([data-long])',b=>{
      b.dataset.long=b.firstChild.textContent;
      b.firstChild.textContent='Sent';
    });
    each('.rp-sub',el=>{
      if(/hover|click/i.test(el.textContent)&&!el.children.length){
        el.dataset.long=el.textContent;
        el.textContent=el.textContent.replace(/hover|click/gi,v=>v[0]==='C'?'Tap':'tap');
      }
    });
  }
  const observer=new MutationObserver(changes=>{
    for(const change of changes) for(const el of change.addedNodes){
      if(el.nodeType===1&&el.isConnected&&el.matches('.app,.tabs,.lim-chip,.lim-n,[data-conv-tab=sent],.rp-heat,.rp-bar,.rp-body,.rp-card,.rp-pills,.table-wrap,.rp-g2,.rp-g3'))enhance(el);
    }
  });
  // Some browsers resize the layout viewport for the keyboard, while
  // others shrink only the visual viewport. Handle either without hiding
  // navigation when a hardware keyboard is attached.
  let restingHeight=innerHeight;
  function keyboard(){
    const typing=document.activeElement?.matches('input:not([type=checkbox],[type=radio],[type=file]),textarea');
    if(!typing)restingHeight=innerHeight;
    const height=window.visualViewport?.height??innerHeight;
    document.documentElement.classList.toggle('m-kb',phone.matches&&typing&&restingHeight-height>120);
  }
  function sync(){
    observer.disconnect();
    keyboard();
    if(phone.matches){
      enhance(host);
      observer.observe(host,{subtree:true,childList:true});
    }else{
      document.querySelector('.m-options')?.close();
      host.querySelectorAll('.m-picker,.m-hours').forEach(e=>e.remove());
      host.querySelectorAll('.m-source').forEach(e=>e.classList.remove('m-source'));
      host.querySelectorAll('.contacts-main tbody tr').forEach(row=>{
        const prior=originals.get(row);
        if(!prior)return;
        row.querySelector('.title-cell').firstChild.textContent=prior[0];
        row.querySelector('.inline-meta').textContent=prior[1];
        row.querySelector('[data-sel]').setAttribute('aria-label',prior[2]);
      });
      host.querySelectorAll('[data-placeholder]').forEach(input=>{
        input.placeholder=input.dataset.placeholder;
        delete input.dataset.placeholder;
      });
      host.querySelectorAll('[data-long]').forEach(e=>{e.firstChild.textContent=e.dataset.long;delete e.dataset.long});
      host.querySelectorAll('.rp-hhead em').forEach((e,h)=>e.textContent=h%3?'':hour(h));
      host.querySelectorAll('.rp-cell').forEach(e=>{
        e.removeAttribute('tabindex');e.removeAttribute('aria-label');e.onfocus=e.onblur=null;
      });
      host.querySelectorAll('.rp-heat').forEach(e=>e.ontouchstart=e.ontouchend=null);
    }
  }
  addEventListener('resize',keyboard);
  addEventListener('focusin',keyboard);
  addEventListener('focusout',()=>requestAnimationFrame(keyboard));
  phone.addEventListener('change',sync);
  sync();
})();
