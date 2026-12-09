import { chromium } from 'playwright'
const browser = await chromium.launch({ executablePath: 'C:/Users/qink3/AppData/Local/ms-playwright/chromium-1255/chrome-win64/chrome.exe' })
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } })
const errs = []
const pending = new Map()
const slow = []
page.on('pageerror', (e) => errs.push((e.stack || e.message || '').slice(0, 300)))
page.on('request', (r) => pending.set(r.url(), Date.now()))
page.on('requestfinished', (r) => {
  const t = Date.now() - (pending.get(r.url()) || Date.now())
  if (t > 500) slow.push(t + 'ms ' + r.url().replace(/^http:\/\/127\.0\.0\.1:5202/, '').slice(0, 90))
  pending.delete(r.url())
})
await page.goto('http://127.0.0.1:5202/', { waitUntil: 'domcontentloaded', timeout: 40000 })
for (const t of [5, 15, 30, 45]) {
  await page.waitForTimeout(t === 5 ? 5000 : 10000)
  const st = await page.evaluate(() => ({ stage: window.__KK_BOOT__?.stage, boot: !!document.querySelector('.kk-boot'), appKids: document.getElementById('app')?.children.length }))
  console.log('t=' + t + 's', JSON.stringify(st), 'pending=' + pending.size)
}
console.log('--- 慢请求')
console.log(slow.sort((a, b) => parseInt(b) - parseInt(a)).slice(0, 10).join('\n'))
console.log('--- 仍在等')
console.log([...pending.keys()].slice(0, 8).map((u) => u.replace(/^http:\/\/127\.0\.0\.1:5202/, '')).join('\n'))
console.log('--- errs'); console.log(errs.slice(0, 5).join('\n'))
await page.screenshot({ path: 'D:/IdeaProjects/.screenshots/kq-web-03.png' })
await browser.close()
