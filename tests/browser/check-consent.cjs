// Run with NODE_PATH pointing to Playwright and .venv installed. All requests are intercepted.
const { chromium } = require('playwright');
const { execFileSync } = require('node:child_process');
const path = require('node:path');
const assert = require('node:assert/strict');
const root = path.resolve(__dirname, '../..');
const html = execFileSync('.venv/bin/python', ['-c', `
from fastapi.testclient import TestClient
from horse_racing.web.app import create_app
with TestClient(create_app(), base_url="https://mapilog.xyz") as client:
    print(client.get("/privacy").text)
`], {cwd:root, encoding:'utf8'});
const url = 'https://mapilog.xyz/privacy';
const key = 'mapilog-analytics-v1';
(async () => {
  const browser = await chromium.launch({ channel:'chrome' });
  try {
    const context = await browser.newContext({ serviceWorkers:'block' });
    const calls = [];
    const errors = [];
    await context.route('**/*', async route => {
      const request = new URL(route.request().url());
      if(request.hostname === 'mapilog.xyz') {
        if(request.pathname === '/privacy') return route.fulfill({contentType:'text/html', body:html});
        if(request.pathname.startsWith('/static/')) {
          return route.fulfill({path:path.join(root,'src/horse_racing/web',request.pathname)});
        }
      }
      if (request.hostname === 'www.googletagmanager.com') {
        calls.push(request.pathname);
        return route.fulfill({contentType:'application/javascript',body:'window.mockGtmLoaded=true;'});
      }
      return route.abort();
    });
    const page = async () => {
      const p = await context.newPage();
      p.setDefaultTimeout(4000);
      p.on('pageerror', err=>errors.push(err.message));
      await p.goto(url);
      return p;
    };
    const a=await page(), b=await page();
    assert.equal(calls.length,0);
    await a.locator('.stats-notice [data-stats-deny]').click();
    await b.locator('.stats-notice').waitFor({state:'hidden'});
    await a.reload();
    assert.equal(calls.length,0);
    await a.locator('main [data-stats-open]').click();
    await a.locator('input[name=analytics-transfer]').check();
    await a.locator('[data-stats-save]').click();
    await a.reload();
    assert.equal(await a.locator('[data-stats-status]').innerText(),'일부 동의 · 수집 안 함');
    await a.locator('main [data-stats-open]').click();
    assert(await a.locator('input[name=analytics-transfer]').isChecked());
    assert(!await a.locator('input[name=analytics-collection]').isChecked());
    assert.equal(calls.length,0);
    await a.locator('input[name=analytics-collection]').check();
    await a.locator('[data-stats-save]').click();
    const started = p=>p.waitForFunction(()=>window.mockGtmLoaded);
    await Promise.all([started(a),started(b)]);
    assert.deepEqual(calls,['/gtm.js','/gtm.js']);
    assert.equal(await a.evaluate(()=>window.dataLayer[0][2].ad_storage),'denied');
    await a.reload();
    await started(a);
    assert.equal(calls.length,3);
    await context.addCookies(['_ga','_ga_X5DM7TMC36','hr-layout'].map(name=>({name,value:'demo',domain:'.mapilog.xyz',path:'/'})));
    await b.locator('footer [data-stats-open]').click();
    await Promise.all([a.waitForEvent('load'),b.waitForEvent('load'),b.locator('#stats-dialog [data-stats-deny]').click()]);
    for (const p of [a,b]) {
      assert.equal(await p.locator('[data-stats-status]').innerText(),'필수만 허용');
      assert.equal(await p.locator('script[src*=googletagmanager]').count(),0);
    }
    const cookies = await context.cookies();
    assert(!cookies.some(c=>c.name.startsWith('_ga')));
    assert(cookies.some(c=>c.name==='hr-layout'));
    for (const value of ['malformed',JSON.stringify({saved:Date.now()-181*86400000,collection:true,transfer:true}),JSON.stringify({saved:Date.now(),collection:true,transfer:false})]) {
      await a.evaluate(([k,v])=>localStorage.setItem(k,v),[key,value]);
      await a.reload();
      assert.equal(await a.locator('script[src*=googletagmanager]').count(),0);
    }
    await a.evaluate(k=>localStorage.removeItem(k),key);
    await a.reload();
    await a.locator('[data-stats-allow]').click();
    await Promise.all([started(a),started(b)]);
    assert.equal(calls.length,5);
    await a.locator('main [data-stats-open]').click();
    assert.equal(await a.locator('#stats-dialog input:checked').count(),2);
    await a.locator('input[name=analytics-transfer]').uncheck();
    await Promise.all([a.waitForEvent('load'),b.waitForEvent('load'),a.locator('[data-stats-save]').click()]);
    assert.equal(await b.locator('[data-stats-status]').innerText(),'일부 동의 · 수집 안 함');
    await a.addInitScript(()=>Object.defineProperty(window,'localStorage',{get(){throw new Error('blocked')}}));
    await a.reload();
    await a.locator('.stats-notice [data-stats-open]').click();
    for(const i of await a.locator('#stats-dialog input').all()) await i.check();
    await a.locator('[data-stats-save]').click();
    assert(await a.locator('.stats-error').isVisible());
    assert.equal(calls.length,5);
    assert.deepEqual(errors,[]);
    console.log('PASS: mock production host, no early tag, refusal, partial consent, both opt-ins, cross-tab sync, reload, withdrawal, cookie cleanup, invalid/expired/blocked storage');
  } finally { await browser.close(); }
})().catch(e=>{console.error(e);process.exitCode=1;});
