import { chromium } from 'file:///D:/IdeaProjects/wang-z/apps/frontend/kk-vue/node_modules/playwright-core/index.mjs';
import fs from 'node:fs';

const OUT = 'D:/IdeaProjects/kkquant-desktop/docs/qa-2026-12-12/evidence';
const EXECUTABLE = 'C:/Users/Administrator/AppData/Local/ms-playwright/chromium-1255/chrome-win64/chrome.exe';
const browser = await chromium.launch({ executablePath: EXECUTABLE, headless: true });
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
const bad = [];
const consoleErrors = [];
const allResponses = [];
page.on('response', res => {
  const item = { status: res.status(), url: res.url(), method: res.request().method(), resourceType: res.request().resourceType() };
  allResponses.push(item);
  if (res.status() >= 400) bad.push(item);
});
page.on('requestfailed', req => {
  bad.push({ failed: true, url: req.url(), method: req.method(), resourceType: req.resourceType(), failure: req.failure()?.errorText });
});
page.on('console', msg => {
  if (msg.type() === 'error') {
    consoleErrors.push({ text: msg.text(), location: msg.location() });
  }
});
page.on('pageerror', err => consoleErrors.push(String(err)));

await page.goto('http://localhost:5188/', { waitUntil: 'networkidle', timeout: 30000 });
await page.waitForTimeout(2000);
const url = page.url();
const title = await page.title();
const body = (await page.locator('body').innerText().catch(() => '')).slice(0, 500);
await page.screenshot({ path: `${OUT}/portal-404-check.png`, fullPage: false });
await browser.close();

const result = { url, title, body, bad, consoleErrors, allResponses };
fs.writeFileSync(`${OUT}/portal-404-check.json`, JSON.stringify(result, null, 2));
console.log(JSON.stringify(result, null, 2));
