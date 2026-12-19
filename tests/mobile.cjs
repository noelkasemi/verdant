// Install Playwright and Chrome. Run with node tests/mobile.cjs, optionally setting PYTHON.
// The fixture uses a disposable database and never starts a delivery worker.
const {chromium} = require('playwright');
const {spawn} = require('node:child_process');
const path = require('node:path');
const assert = require('node:assert/strict');
const readline = require('node:readline');

async function test(browser, url) {
  const page = await browser.newPage({viewport:{width:390,height:844},isMobile:true,hasTouch:true});
  const errors = [];
  page.on('pageerror', e=>errors.push(e.message));
  page.setDefaultTimeout(6000);
  const el = selector=>page.locator(selector).first();
  const tap = selector=>el(selector).tap();
  const visible = selector=>el(selector).waitFor({state:'visible'});
  const cdp = await page.context().newCDPSession(page);
  async function swipe(selector, dx, dy) {
    const target=el(selector);
    await target.evaluate(node=>node.scrollIntoView({block:'center'}));
    const box=await target.boundingBox();
    const x=box.x+box.width*.75, y=box.y+box.height/2;
    const move=(type,points)=>cdp.send('Input.dispatchTouchEvent',{type,touchPoints:points});
    await move('touchStart',[{x,y}]);
    for(let i=1;i<=10;i++) {
      await move('touchMove',[{x:x+dx*i/10,y:y+dy*i/10}]);
      await page.evaluate(()=>new Promise(requestAnimationFrame));
    }
    await move('touchEnd',[]);
  }
  const dock = target=>tap('[data-dock="'+target+'"]');
  const more = async target=>{
    await dock('more');
    await tap('.mobile-sheet [data-nav="'+target+'"]');
    await visible('[data-page="'+target+'"]');
  };
  const fit = async name=>{
    const overflow = await page.evaluate(()=>{
      const all = [...document.querySelectorAll('.modal,.mobile-sheet,.form-panel,.panel,.table-wrap,.mobile-dock,.topbar')];
      return [document.documentElement,...all].filter(e=>e.clientWidth && e.scrollWidth>e.clientWidth+2)
        .map(e=>[e.className||e.tagName,e.clientWidth,e.scrollWidth]);
    });
    assert.deepEqual(overflow,[],name+' '+JSON.stringify(overflow));
  };
  await page.goto(url);
  await visible('.ob-next');
  await fit('Welcome');
  await tap('.ob-next');
  await tap('.ob-back');
  await tap('.ob-skip');
  await page.fill('[name=password]','offline-sample-test');
  await tap('.login-box button');
  await visible('.mobile-dock');
  await fit('Dashboard');
  await tap('.theme-toggle');
  await tap('.theme-toggle');

  await dock('conversations');
  for (const tab of ['sent','replies','all']) await tap('[data-conv-tab="'+tab+'"]');
  await page.fill('#conv-search','Customer 1');
  await tap('[data-chat]');
  await visible('.mobile-back');
  await page.fill('#reply-text','Keep this draft');
  await tap('.mobile-back');
  await tap('[data-chat]');
  await visible('#reply-text');
  assert.equal(await el('#reply-text').inputValue(),'Keep this draft');
  await page.goBack();
  await visible('#conv-search');
  assert.equal(await el('#conv-search').inputValue(),'Customer 1');

  await dock('campaigns');
  await swipe('.toolbar .tabs',-145,0);
  await page.waitForFunction(()=>document.querySelector('.toolbar .tabs').scrollLeft>40);
  await visible('[data-filter=all].active');
  for(const key of ['draft','scheduled','completed','missed','interrupted','cancelled','all']) {
    await tap('[data-filter="'+key+'"]');
    await visible('.tab.active[data-filter="'+key+'"]');
  }
  await tap('.col-act [data-retry-campaign]');
  await fit('Retry');
  await tap('#modal-close');
  await tap('tr[data-open-camp="1"]');
  await visible('[data-cd-report]');
  await fit('Campaign detail');
  await tap('[data-camp-back]');
  await tap('[data-action=new]');
  await page.fill('#campaign-form [name=name]','Offline offer');
  await page.fill('[name=body]','A sample message');
  await el('[name=repeat]').selectOption('weekly');
  await tap('.mobile-editor button:last-child');
  await visible('.phone-wrap');
  assert.match(await el('#bubble-inner').textContent(),/sample message/);
  await tap('.mobile-editor button:first-child');
  assert.equal(await el('[name=repeat]').inputValue(),'weekly');
  await tap('[value=draft]');
  await visible('.camp-table');

  await dock('contacts');
  await tap('.lists-toggle');
  await tap('[data-list-view="1"]');
  await tap('[data-action=edit-list]');
  await tap('#modal-close');
  await tap('[data-sel]');
  await tap('[data-action=add-to-list]');
  await fit('Add to list');
  await tap('#modal-close');
  await tap('[data-action=clear-sel]');
  await tap('[data-contact-more]');
  await tap('[data-status]');
  await tap('#modal-close');
  await tap('[data-action=add-contact]');
  await page.fill('.modal [name=phone]','0691234567');
  await page.fill('.modal [name=name]','Example');
  await tap('#modal-confirm');
  await el('.modal').waitFor({state:'hidden'});
  await tap('[data-nav=import]');
  await page.setInputFiles('#file',{name:'sample.csv',mimeType:'text/csv',
    buffer:Buffer.from('name,phone,consent\nNew,0681234567,yes\nRepeat,0681234567,yes\nDuplicate,0691234567,yes\nIssue,bad,yes\n')});
  await tap('#preview-import');
  await visible('#commit-import');
  await fit('Import review');
  await tap('[data-dup=all]');
  await tap('[data-dup=none]');
  await tap('#commit-import');
  await visible('.mobile-tools');
  await tap('.mobile-tools summary');
  await tap('[data-nav=imports]');
  await tap('[data-open-run]');
  for (const tab of ['duplicate','imported','issue']) {
    await tap('[data-run-tab="'+tab+'"]');
    await fit('Import history '+tab);
  }
  await dock('contacts');
  await tap('.mobile-tools summary');
  await tap('[data-nav=blocked]');
  await visible('.lim-metrics');
  await fit('Blocked');

  await more('templates');
  await page.evaluate(()=>{
    remoteTemplates=[{name:'winter_welcome_message',language:'en',category:'MARKETING',
      supported:true,status:'APPROVED',body:'A sample',components:[{type:'BODY',text:'A sample'}]}];
    render();
  });
  await tap('[data-tpl-view]');
  await visible('.modal-tpl');
  await fit('Approved template');
  await tap('#modal-close');
  await tap('[data-starter]');
  await tap('[data-tset=type][data-v=mpm]');
  await tap('[data-tset=type][data-v=catalog]');
  await tap('[data-tset=type][data-v=default]');
  await tap('[data-addbtn=URL]');
  await tap('[data-addvar]');
  await fit('Template editor');
  await tap('.mobile-editor button:last-child');
  await fit('Template preview');
  await tap('.mobile-editor button:first-child');
  await tap('[data-rmbtn]');

  await more('settings');
  await tap('.mobile-links button');
  await tap('[data-text-size=xxl]');
  await fit('Huge text');
  await tap('[data-text-reset]');
  await tap('[data-edit-sender]');
  await tap('#modal-close');
  await tap('[data-action=catalog-import]');
  await page.fill('#imp-text','code,name,price\n01,Sample item,10\n02,Second sample,20');
  await visible('#imp-preview.ok');
  await fit('Product import');
  await tap('#modal-confirm');
  await el('.modal').waitFor({state:'hidden'});
  await page.evaluate(()=>openPicker({items:[],done:()=>{}}));
  await tap('.pp-card');
  await tap('[data-cover]');
  await fit('Product picker');
  await tap('#modal-close');
  await dock('more');
  await tap('.mobile-sheet .usage-card');
  await fit('Usage');
  await tap('#modal-close');

  await more('reports');
  await visible('.rp-kpis');
  await tap('.mobile-filters');
  await tap('[data-rp-compare]');
  await tap('.mobile-filters');
  await tap('[data-rp-days=custom]');
  await visible('[data-rp-apply]');
  await tap('[data-rp-apply]');
  await visible('.rp-kpis');
  await tap('#rp-menu-btn');
  await visible('[data-rp-export]');
  const [download]=await Promise.all([page.waitForEvent('download'),tap('[data-rp-export="pdf:data"]')]);
  assert.match(download.suggestedFilename(),/\.pdf$/);
  for(const tab of ['campaigns','messages','replies','spend','links','audience','overview']) {
    await tap('.rp-tabs [data-rp-tab="'+tab+'"]');
    await visible('.rp-tabs .active[data-rp-tab="'+tab+'"]');
    await fit('Report '+tab);
    if(tab==='campaigns'){
      await tap('[data-rp-sort]');
      await tap('[data-rp-camp]');
      await tap('[data-rp-back]');
    }
    if(tab==='links'){
      await tap('[data-rp-ga4]');
      await fit('Analytics settings');
      await tap('#modal-close');
    }
  }
  await tap('[data-rp-heat=sent]');
  await swipe('.rp-heat',-120,0);
  await page.waitForFunction(()=>document.querySelector('.rp-heat').scrollLeft>40);
  await tap('.rp-hit');
  await visible('.rp-tip.on');
  await swipe('.rp-hit',-100,0);
  await visible('.rp-tip.on');
  await swipe('.rp-hit',0,-130);
  await el('.rp-tip.on').waitFor({state:'hidden'});
  await tap('.rp-help');
  await visible('.rp-tip.on');
  await dock('dashboard');
  for (const [width,height] of [[320,568],[360,780],[430,932],[844,390],[768,1024]]) {
    await page.setViewportSize({width,height});
    for (const target of ['dashboard','contacts','campaigns','conversations','templates','settings','reports']) {
      await page.evaluate(target=>go(target),target);
      await visible('.mobile-dock');
      await fit(target+' '+width);
    }
  }
  await page.setViewportSize({width:1440,height:900});
  await visible('.sidebar .nav');
  await el('.mobile-dock').waitFor({state:'detached'});
  await visible('.dd-btn');
  assert.deepEqual(errors,[]);
  console.log('Mobile workflows and viewport checks passed');
}

(async()=>{
  const fixture=spawn(process.env.PYTHON||'python',[path.join(__dirname,'mobile_fixture.py')],{stdio:['pipe','pipe','inherit']});
  fixture.on('error',err=>{throw err});
  let browser;
  try {
    const lines=readline.createInterface({input:fixture.stdout});
    const {value:url}=await lines[Symbol.asyncIterator]().next();
    assert.match(url,/^http:\/\/127\.0\.0\.1:\d+$/);
    browser=await chromium.launch({channel:'chrome'});
    await test(browser,url);
  } finally {
    fixture.stdin.end();
    await browser?.close();
  }
})().catch(e=>{console.error(e);process.exitCode=1});
