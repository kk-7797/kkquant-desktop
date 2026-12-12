import { chromium } from 'file:///D:/IdeaProjects/wang-z/apps/frontend/kk-vue/node_modules/playwright-core/index.mjs';
const browser = await chromium.launch({ headless: true, executablePath: 'C:/Users/Administrator/AppData/Local/ms-playwright/chromium-1255/chrome-win64/chrome.exe' });
const page = await browser.newPage({ viewport: { width: 1440, height: 900 }, locale: 'zh-CN' });
await page.goto('http://localhost:5182/login', { waitUntil: 'domcontentloaded' });
await page.waitForTimeout(2000);
await page.locator('input:visible').nth(0).fill('admin');
await page.locator('input[type="password"]').first().fill('admin123');
await page.locator('input[type="password"]').first().press('Enter');
await page.waitForTimeout(5000);
await page.goto('http://localhost:5182/quant/strategy', { waitUntil: 'domcontentloaded' });
await page.waitForTimeout(5000);
await page.getByRole('button', { name: /新建策略/ }).first().click();
await page.waitForTimeout(2000);
await page.screenshot({ path: 'D:/IdeaProjects/kkquant-desktop/docs/qa-2026-12-12/evidence/vue-create-dialog.png' });
const data = await page.evaluate(() => {
  const visible = (el) => { const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
  return {
    url: location.href,
    dialogs: Array.from(document.querySelectorAll('.el-dialog, .el-drawer, [role="dialog"]')).filter(visible).map((d) => ({
      text: d.innerText.slice(0, 2000),
      inputs: Array.from(d.querySelectorAll('input,textarea,select')).filter(visible).map((i) => ({ tag: i.tagName, type: i.type, placeholder: i.placeholder, value: i.value, name: i.name, label: i.closest('.el-form-item')?.querySelector('label')?.innerText || '' })),
      buttons: Array.from(d.querySelectorAll('button')).filter(visible).map((b) => b.innerText.trim()).filter(Boolean),
    })),
  };
});
console.log(JSON.stringify(data, null, 2));
await browser.close();
