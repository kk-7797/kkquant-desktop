import { chromium } from 'file:///D:/IdeaProjects/wang-z/apps/frontend/kk-vue/node_modules/playwright-core/index.mjs';
import fs from 'node:fs';

const OUT = 'D:/IdeaProjects/kkquant-desktop/docs/qa-2026-12-12/evidence';
fs.mkdirSync(OUT, { recursive: true });
const EXECUTABLE = 'C:/Users/Administrator/AppData/Local/ms-playwright/chromium-1255/chrome-win64/chrome.exe';
const result = { startedAt: new Date().toISOString(), checks: [] };

const browser = await chromium.launch({ executablePath: EXECUTABLE, headless: true });

async function checkAppUnauth() {
  const context = await browser.newContext({ viewport: { width: 390, height: 844 } });
  const page = await context.newPage();
  const errors = [];
  page.on('pageerror', e => errors.push(String(e)));
  await page.goto('http://localhost:5173/#/pages/strategy/list', { waitUntil: 'networkidle', timeout: 30000 });
  await page.waitForTimeout(1500);
  const url = page.url();
  const bodyText = await page.locator('body').innerText().catch(() => '');
  const passed = url.includes('/pages/login/login') || bodyText.includes('登录');
  result.checks.push({
    name: 'app-unauth-strategy-redirect',
    passed,
    url,
    bodyText: bodyText.slice(0, 300),
    errors,
  });
  await context.close();
}

async function checkVueAnalyticsAuth() {
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  const page = await context.newPage();
  const analytics = [];
  page.on('request', req => {
    if (req.url().includes('/logs/analytics') && req.method() === 'POST') {
      analytics.push({
        url: req.url(),
        hasAuthorization: !!req.headers()['authorization'],
        authorizationPrefix: req.headers()['authorization']?.slice(0, 12) || '',
      });
    }
  });
  page.on('response', async res => {
    if (res.url().includes('/logs/analytics') && res.request().method() === 'POST') {
      const item = analytics.find(x => x.url === res.url() && x.status === undefined);
      if (item) {
        item.status = res.status();
        try { item.body = (await res.text()).slice(0, 300); } catch { /* ignore */ }
      }
    }
  });

  await page.goto('http://localhost:5182/#/login', { waitUntil: 'networkidle', timeout: 30000 });
  await page.waitForTimeout(500);
  await page.locator('input[autocomplete="username"], input[type="text"]').first().fill('admin');
  await page.locator('input[type="password"]').first().fill('admin123');
  await page.locator('button[type="submit"]').first().click();
  await page.waitForTimeout(6000);
  const url = page.url();
  const passed = analytics.some(x => x.hasAuthorization && x.status && x.status < 400);
  result.checks.push({
    name: 'vue-analytics-authenticated',
    passed,
    url,
    analytics,
  });
  await context.close();
}

try {
  await checkAppUnauth();
  await checkVueAnalyticsAuth();
} finally {
  await browser.close();
}

result.finishedAt = new Date().toISOString();
fs.writeFileSync(`${OUT}/post-fix-ui-check.json`, JSON.stringify(result, null, 2));
console.log(JSON.stringify(result, null, 2));
const failed = result.checks.filter(x => !x.passed);
process.exit(failed.length ? 1 : 0);
