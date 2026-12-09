import { chromium } from 'playwright'

const PORT = process.argv[2] || '5202'
const browser = await chromium.launch({
  executablePath: 'C:/Users/qink3/AppData/Local/ms-playwright/chromium-1255/chrome-win64/chrome.exe',
})
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } })
const logs = []
page.on('console', (m) => logs.push(m.type() + ':' + m.text().slice(0, 180)))
page.on('pageerror', (e) => logs.push('PAGEERROR:' + (e.message || '').slice(0, 200)))

await page.goto('http://127.0.0.1:' + PORT + '/', { waitUntil: 'domcontentloaded', timeout: 30000 })
console.log('goto ok')

const snap = async (tag) => {
  const s = await page.evaluate(() => {
    const boot = document.querySelector('.boot-overlay, .boot-mask, [class*="boot"]')
    return {
      boot: boot ? (boot.className || '').slice(0, 60) + ' | visible=' + (boot.offsetParent !== null || boot.getBoundingClientRect().height > 0) : 'none',
      text: (document.body.innerText || '').replace(/\s+/g, ' ').slice(0, 120),
      dialogs: document.querySelectorAll('.el-dialog, .el-drawer').length,
    }
  })
  console.log(tag, JSON.stringify(s))
}
await page.waitForTimeout(1500); await snap('t1.5s'); await page.screenshot({ path: 'D:/IdeaProjects/.screenshots/kq-web-01.png' })
await page.waitForTimeout(3000); await snap('t4.5s')
await page.waitForTimeout(5000); await snap('t9.5s'); await page.screenshot({ path: 'D:/IdeaProjects/.screenshots/kq-web-02.png' })
console.log('--- console ---')
console.log(logs.slice(0, 12).join('\n'))
await browser.close()
