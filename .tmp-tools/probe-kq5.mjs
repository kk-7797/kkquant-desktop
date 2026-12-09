import { chromium } from 'playwright'

const OUT = 'D:/IdeaProjects/.screenshots'
const browser = await chromium.launch({
  executablePath: 'C:/Users/qink3/AppData/Local/ms-playwright/chromium-1255/chrome-win64/chrome.exe'
})
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } })
const logs = []
page.on('console', (m) => logs.push(m.type() + ': ' + m.text().slice(0, 160)))
page.on('pageerror', (e) => logs.push('pageerror: ' + e.message.slice(0, 200)))
await page.goto('http://127.0.0.1:5199/', { waitUntil: 'domcontentloaded', timeout: 30000 }).catch((e) => console.log('goto:', e.message))
await page.waitForTimeout(12000)
const state = await page.evaluate(() => ({
  hasBoot: !!document.querySelector('.boot-overlay, .kk-boot, [class*=boot]'),
  bodyText: document.body.innerText.replace(/\n/g, ' | ').slice(0, 300),
  appChildren: document.getElementById('app')?.children.length ?? -1,
}))
console.log(JSON.stringify(state, null, 1))
console.log('logs:', logs.slice(0, 12).join('\n'))
await page.screenshot({ path: OUT + '/kq-dev-02.png' })
await browser.close()
