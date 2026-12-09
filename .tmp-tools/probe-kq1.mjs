import { chromium } from 'playwright'
import fs from 'node:fs'

const OUT = 'D:/IdeaProjects/.screenshots'
fs.mkdirSync(OUT, { recursive: true })

const browser = await chromium.launch({
  executablePath: 'C:/Users/qink3/AppData/Local/ms-playwright/chromium-1255/chrome-win64/chrome.exe'
})
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } })
page.on('console', (m) => { if (m.type() === 'error') console.log('[err]', m.text().slice(0, 120)) })
await page.goto('http://127.0.0.1:5199/', { waitUntil: 'networkidle', timeout: 40000 }).catch(e => console.log('goto:', e.message))
await page.waitForTimeout(2500)
const title = await page.title()
const body = (await page.locator('body').innerText().catch(() => '')).slice(0, 400).replace(/\n/g, ' | ')
console.log('title:', title)
console.log('text:', body)
await page.screenshot({ path: OUT + '/kq-dev-01.png' })
console.log('shot ok')
await browser.close()
