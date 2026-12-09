import { chromium } from 'playwright'
const browser = await chromium.launch({ executablePath: 'C:/Users/qink3/AppData/Local/ms-playwright/chromium-1255/chrome-win64/chrome.exe' })
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } })
const cons = []
page.on('console', (m) => cons.push(m.type() + ':' + m.text().slice(0, 300)))
page.on('pageerror', (e) => cons.push('PAGEERROR:' + (e.message || '').slice(0, 300)))
await page.goto('http://127.0.0.1:5202/', { waitUntil: 'domcontentloaded', timeout: 60000 })
for (let i = 0; i < 6; i++) {
  await page.waitForTimeout(10000)
  const st = await page.evaluate(() => ({
    stage: window.__KK_BOOT__?.stage,
    err: window.__KK_BOOT__?.error,
    panel: (document.getElementById('app')?.innerText || '').replace(/\s+/g, ' ').slice(0, 300),
  }))
  console.log('t=' + (i + 1) * 10 + 's', JSON.stringify(st))
  if (st.stage === 'mounted') break
}
console.log('--- console')
console.log(cons.filter((c) => c.includes('error') || c.includes('Error') || c.includes('Boot')).slice(-8).join('\n'))
await page.screenshot({ path: 'D:/IdeaProjects/.screenshots/kq-web-04.png' })
await browser.close()
