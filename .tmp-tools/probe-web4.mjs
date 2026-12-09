import { chromium } from 'playwright'
const browser = await chromium.launch({ executablePath: 'C:/Users/qink3/AppData/Local/ms-playwright/chromium-1255/chrome-win64/chrome.exe' })
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } })
const cons = []
page.on('console', (m) => { const t = m.text(); if (/error|Error|Boot|reload/i.test(t)) cons.push(m.type() + ':' + t.slice(0, 200)) })
page.on('pageerror', (e) => cons.push('PAGEERROR:' + (e.message || '').slice(0, 200)))
await page.goto('http://127.0.0.1:5202/', { waitUntil: 'domcontentloaded', timeout: 60000 })

const state = async () => {
  try {
    return await page.evaluate(() => ({
      stage: window.__KK_BOOT__?.stage || 'unknown',
      err: (window.__KK_BOOT__?.error || '').slice(0, 160),
      bootVisible: !!document.querySelector('.kk-boot'),
      texts: (document.body.innerText || '').replace(/\s+/g, ' ').slice(0, 100),
    }))
  } catch (e) { return { stage: 'navigating' } }
}

let last = null
for (let i = 0; i < 18; i++) {
  await page.waitForTimeout(8000)
  const s = await state()
  console.log('t=' + (i + 1) * 8 + 's', JSON.stringify(s))
  last = s
  if (s.stage === 'mounted' && !s.bootVisible) break
  if (s.stage === 'failed') break
}
console.log('--- console'); console.log(cons.slice(-6).join('\n'))
await page.screenshot({ path: 'D:/IdeaProjects/.screenshots/kq-web-05.png' }).catch(() => {})
await browser.close()
