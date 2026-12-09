import { chromium } from 'playwright'
const browser = await chromium.launch({ executablePath: 'C:/Users/qink3/AppData/Local/ms-playwright/chromium-1255/chrome-win64/chrome.exe' })
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } })
const errs = []
page.on('pageerror', (e) => errs.push((e.stack || e.message || '').slice(0, 400)))
page.on('console', (m) => { if (m.type() === 'error') errs.push('CONSOLE:' + m.text().slice(0, 200)) })
await page.goto('http://127.0.0.1:5202/', { waitUntil: 'domcontentloaded', timeout: 30000 })
await page.waitForTimeout(8000)
const st = await page.evaluate(() => ({
  boot: window.__KK_BOOT__ || null,
  staticBoot: !!document.getElementById('kk-boot-static'),
  appChildren: document.getElementById('app') ? document.getElementById('app').children.length : 'no-app',
  appHTML: (document.getElementById('app')?.innerHTML || '').slice(0, 120),
}))
console.log(JSON.stringify(st, null, 1))
console.log('--- errs')
console.log(errs.slice(0, 6).join('\n'))
await browser.close()
