import { chromium } from 'file:///D:/IdeaProjects/wang-z/apps/frontend/kk-vue/node_modules/playwright-core/index.mjs';
import fs from 'node:fs';

const OUT = 'D:/IdeaProjects/kkquant-desktop/docs/qa-2026-12-12/evidence';
const browser = await chromium.launch({
  headless: true,
  executablePath: 'C:/Users/Administrator/AppData/Local/ms-playwright/chromium-1255/chrome-win64/chrome.exe',
});
const results = [];

async function debug(name, url, steps) {
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, locale: 'zh-CN' });
  const page = await context.newPage();
  const reqs = [];
  page.on('request', (r) => { if (r.url().includes('/auth/')) reqs.push({ phase: 'request', method: r.method(), url: r.url(), post: r.postData() }); });
  page.on('response', async (r) => {
    if (r.url().includes('/auth/')) {
      let body = '';
      try { body = (await r.text()).slice(0, 800); } catch { /* 读取响应体失败则留空 */ }
      reqs.push({ phase: 'response', status: r.status(), url: r.url(), body });
    }
  });
  try {
    await page.goto(url, { waitUntil: 'domcontentloaded', timeout: 30000 });
    await page.waitForTimeout(2500);
    await steps(page);
    await page.waitForTimeout(6000);
    const text = await page.locator('body').innerText().catch(() => '');
    const inputs = await page.locator('input:visible').evaluateAll((els) => els.map((e) => ({ type: e.type, placeholder: e.placeholder, value: e.value, name: e.name })));
    await page.screenshot({ path: `${OUT}/${name}-login-debug.png` });
    results.push({ name, finalUrl: page.url(), text: text.slice(0, 1000), inputs, reqs });
  } catch (e) {
    results.push({ name, error: String(e), reqs });
  } finally {
    await context.close();
  }
}

await debug('portal', 'http://localhost:5188/', async (page) => {
  await page.locator('input[autocomplete="username"]').fill('admin');
  await page.locator('input[type="password"]').fill('admin123');
  await page.locator('button[type="submit"]').click();
});

await debug('vue', 'http://localhost:5182/login', async (page) => {
  await page.waitForTimeout(1000);
  const inputs = page.locator('input:visible');
  await inputs.nth(0).fill('admin');
  await inputs.nth(1).fill('admin123');
  const btn = page.locator('button:visible', { hasText: /^登\s*录$/ }).first();
  await btn.click();
});

await debug('app', 'http://localhost:5173/#/pages/login/account-login', async (page) => {
  await page.waitForTimeout(1500);
  await page.locator('input').nth(0).fill('admin');
  await page.locator('input[type="password"]').fill('admin123');
  // ProtocolBar 通常把可点区域放在协议行；优先点自定义复选框/协议容器。
  const candidates = [
    page.locator('.protocol-checkbox, .checkbox, [class*="checkbox"]').first(),
    page.locator('text=/我已阅读并同意/').first(),
  ];
  for (const c of candidates) {
    try { if (await c.count()) { await c.click({ force: true, timeout: 3000 }); break; } } catch { /* 候选定位失败则尝试下一个 */ }
  }
  await page.locator('.login-btn').first().click();
});

await browser.close();
fs.writeFileSync(`${OUT}/login-debug.json`, JSON.stringify(results, null, 2), 'utf8');
for (const r of results) {
  console.log(`\n=== ${r.name} ${r.finalUrl || r.error} ===`);
  console.log('inputs', JSON.stringify(r.inputs));
  console.log('text', (r.text || '').replace(/\s+/g, ' ').slice(0, 500));
  for (const x of r.reqs) console.log(x.phase, x.status || x.method, x.url, x.post || x.body || '');
}
