import { chromium } from 'playwright'

const browser = await chromium.launch({
  executablePath: 'C:/Users/qink3/AppData/Local/ms-playwright/chromium-1255/chrome-win64/chrome.exe'
})
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } })
const logs = []
const failed = []
page.on('console', (m) => logs.push(m.type() + ': ' + m.text().slice(0, 200)))
page.on('pageerror', (e) => logs.push('pageerror: ' + (e.stack || e.message).slice(0, 300)))
page.on('requestfailed', (r) => failed.push(r.url().slice(0, 120) + ' :: ' + (r.failure() ? r.failure().errorText : '')))

page.goto('http://127.0.0.1:5199/', { waitUntil: 'commit', timeout: 15000 }).catch((e) => logs.push('goto: ' + e.message))
await page.waitForTimeout(9000)

const st = await page.evaluate(() => ({
  readyState: document.readyState,
  hasBoot: !!document.querySelector('.boot-overlay, [class*=boot-overlay], [class*=boot]'),
  bodyText: (document.body?.innerText || '').replace(/\n/g, ' | ').slice(0, 200),
  scripts: [...document.querySelectorAll('script')].map((s) => s.src || 'inline').slice(0, 6),
})).catch((e) => ({ err: e.message }))
console.log(JSON.stringify(st, null, 1))
console.log('--- console')
console.log(logs.slice(0, 15).join('\n'))
console.log('--- 失败请求', failed.length)
console.log(failed.slice(0, 8).join('\n'))
await page.screenshot({ path: 'D:/IdeaProjects/.screenshots/kq-dev-03.png' })
await browser.close()
