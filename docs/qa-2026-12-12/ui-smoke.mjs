import { chromium } from 'file:///D:/IdeaProjects/wang-z/apps/frontend/kk-vue/node_modules/playwright-core/index.mjs';
import fs from 'node:fs';

const GATEWAY = process.env.GATEWAY_URL || 'http://100.115.186.85:9999';
const OUT = 'D:/IdeaProjects/kkquant-desktop/docs/qa-2026-12-12/evidence';
fs.mkdirSync(OUT, { recursive: true });
const stamp = new Date().toISOString().replace(/[-:T.Z]/g, '').slice(0, 14);
const UI_NAME = `AUTO_UI_${stamp}`;
const UI_CODE = `AUTO_UI_${stamp}`;

const apps = [
  { name: 'portal', base: 'http://localhost:5188', strategyPath: '/portal/assets', mobilePath: '/portal/assets' },
  { name: 'vue', base: 'http://localhost:5182', strategyPath: '/quant/strategy', mobilePath: '/quant/strategy' },
  { name: 'app', base: 'http://localhost:5173', strategyPath: '/#/pages/strategy/list', mobilePath: '/#/pages/strategy/list' },
];
const viewports = [
  { key: 'desktop', width: 1440, height: 900 },
  { key: 'mobile', width: 390, height: 844 },
];

async function api(path, options = {}) {
  const res = await fetch(`${GATEWAY}${path}`, {
    ...options,
    headers: { 'Content-Type': 'application/json', ...(options.headers || {}) },
    signal: AbortSignal.timeout(20000),
  });
  const text = await res.text();
  let body = null;
  try { body = text ? JSON.parse(text) : null; } catch { body = text; }
  return { status: res.status, body };
}

async function setupStrategy() {
  const login = await api('/auth/login', { method: 'POST', body: JSON.stringify({ username: 'admin', password: 'admin123' }) });
  const token = login.body?.data?.token;
  const created = await api('/quant/strategy', {
    method: 'POST',
    headers: { Authorization: `Bearer ${token}` },
    body: JSON.stringify({
      strategyName: UI_NAME,
      strategyCode: UI_CODE,
      strategyType: 'SINGLE',
      market: 'A',
      status: 'DRAFT',
      description: 'UI跨端可见性测试',
      strategySource: "print('ui')",
    }),
  });
  return { token, id: created.body?.data, name: UI_NAME, code: UI_CODE, createStatus: created.status, createBody: created.body };
}

async function cleanupStrategy(token, id) {
  if (!id) return null;
  return api(`/quant/strategy/${id}`, { method: 'DELETE', headers: { Authorization: `Bearer ${token}` } });
}

async function loginInPage(page, app) {
  await page.goto(app.base, { waitUntil: 'domcontentloaded', timeout: 30000 });
  await page.waitForTimeout(2500);
  const urlBefore = page.url();
  let inputCount = 0;

  if (app.name === 'portal') {
    for (let attempt = 0; attempt < 2; attempt += 1) {
      await page.locator('input[autocomplete="username"]').waitFor({ state: 'visible', timeout: 10000 });
      await page.locator('input[autocomplete="username"]').fill('admin');
      await page.locator('input[type="password"]').fill('admin123');
      await page.locator('button[type="submit"]').click({ timeout: 8000 });
      await page.waitForTimeout(5000);
      const text = await page.locator('body').innerText().catch(() => '');
      if (!/登录失败|请输入用户名和密码/.test(text)) break;
      await page.waitForTimeout(2500);
    }
    inputCount = await page.locator('input:visible').count();
  } else if (app.name === 'app') {
    await page.goto(`${app.base}/#/pages/login/account-login`, { waitUntil: 'domcontentloaded', timeout: 30000 });
    await page.waitForTimeout(2000);
    await page.locator('input').first().waitFor({ state: 'visible', timeout: 10000 });
    await page.locator('input').nth(0).fill('admin');
    await page.locator('input[type="password"]').fill('admin123');
    const agreement = page.locator('.protocol-bar').first();
    if (await agreement.count()) {
      const checked = await agreement.evaluate((el) => el.classList.contains('checked')).catch(() => false);
      if (!checked) await page.locator('.protocol-bar .checkbox').first().click({ force: true, timeout: 5000 });
    }
    await page.locator('.login-btn').first().click({ timeout: 8000 });
    await page.waitForTimeout(6000);
    inputCount = await page.locator('input:visible').count();
  } else {
    await page.waitForTimeout(1000);
    const inputs = page.locator('input:visible');
    inputCount = await inputs.count();
    if (inputCount >= 2) {
      await inputs.nth(0).fill('admin');
      await inputs.nth(1).fill('admin123');
      await page.locator('input[type="password"]').first().press('Enter');
      await page.waitForTimeout(6000);
    }
  }

  const urlAfter = page.url();
  const bodyText = await page.locator('body').innerText({ timeout: 5000 }).catch(() => '');
  const stillLogin = /login/i.test(urlAfter) && /密码|账号登录|欢迎登录|请输入/.test(bodyText.slice(0, 800));
  return { urlBefore, urlAfter, stillLogin, inputCount, bodyHead: bodyText.slice(0, 800) };
}

async function runCase(browser, app, vp, setup) {
  const context = await browser.newContext({
    viewport: { width: vp.width, height: vp.height },
    locale: 'zh-CN',
    ignoreHTTPSErrors: true,
  });
  const page = await context.newPage();
  const consoleErrors = [];
  const pageErrors = [];
  const failedRequests = [];
  page.on('console', (msg) => {
    if (msg.type() === 'error') consoleErrors.push(msg.text().slice(0, 500));
  });
  page.on('pageerror', (err) => pageErrors.push(String(err).slice(0, 500)));
  page.on('response', (res) => {
    const status = res.status();
    if (status >= 400 && !res.url().includes('/favicon')) {
      failedRequests.push({ status, url: res.url().slice(0, 300) });
    }
  });

  let login;
  try {
    login = await loginInPage(page, app);
  } catch (error) {
    login = { error: String(error?.message || error), urlAfter: page.url() };
  }
  const targetPath = vp.key === 'mobile' ? app.mobilePath : app.strategyPath;
  const targetUrl = `${app.base}${targetPath}`;
  let nav = { url: '', title: '', textLength: 0, hasStrategy: false, textHead: '' };
  try {
    await page.goto(targetUrl, { waitUntil: 'domcontentloaded', timeout: 30000 });
    await page.waitForTimeout(6000);
    nav.url = page.url();
    nav.title = await page.title().catch(() => '');
    const text = await page.locator('body').innerText({ timeout: 8000 }).catch(() => '');
    nav.textLength = text.length;
    nav.hasStrategy = text.includes(UI_NAME);
    nav.textHead = text.replace(/\s+/g, ' ').slice(0, 1200);
  } catch (e) {
    nav.error = String(e).slice(0, 500);
  }

  const shot = `${OUT}/${app.name}-${vp.key}-strategy.png`;
  await page.screenshot({ path: shot, fullPage: false }).catch(() => {});
  await context.close();
  return {
    app: app.name,
    viewport: vp.key,
    targetUrl,
    login,
    nav,
    screenshot: shot,
    consoleErrors: consoleErrors.slice(0, 10),
    pageErrors: pageErrors.slice(0, 10),
    failedRequests: failedRequests.slice(0, 20),
  };
}

const setup = await setupStrategy();
const results = {
  startedAt: new Date().toISOString(),
  uiName: UI_NAME,
  setup,
  cases: [],
};
let browser;
try {
  browser = await chromium.launch({
    headless: true,
    executablePath: 'C:/Users/Administrator/AppData/Local/ms-playwright/chromium-1255/chrome-win64/chrome.exe',
  });
  for (const app of apps) {
    for (const vp of viewports) {
      process.stdout.write(`RUN ${app.name}/${vp.key}\n`);
      const item = await runCase(browser, app, vp, setup);
      results.cases.push(item);
      console.log(`  login=${!item.login.stillLogin} hasData=${item.nav.hasStrategy} errors=${item.consoleErrors.length + item.pageErrors.length} reqFail=${item.failedRequests.length}`);
    }
  }
} catch (error) {
  results.fatal = { message: error?.message, stack: error?.stack };
} finally {
  if (browser) await browser.close().catch(() => {});
  results.finishedAt = new Date().toISOString();
  results.cleanup = await cleanupStrategy(setup.token, setup.id).catch((e) => ({ error: e.message }));
  fs.writeFileSync(`${OUT}/ui-smoke.json`, JSON.stringify(results, null, 2), 'utf8');
}
console.log(`DONE ${OUT}/ui-smoke.json`);
