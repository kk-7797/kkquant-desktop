import { chromium } from 'playwright'
import fs from 'node:fs'

const root = 'D:/IdeaProjects/kkquant-desktop/kkquant-desktop'
const ep = root + '/node_modules/element-plus/dist/index.css'
const tok = 'D:/IdeaProjects/kk-design-system/scripts/_t.css'
const app = 'D:/IdeaProjects/kk-design-system/scripts/_t2.css'
console.log('存在:', fs.existsSync(ep), fs.existsSync(tok), fs.existsSync(app))

const html = `<!doctype html><html data-theme="dark"><head><meta charset="utf-8">
<link rel="stylesheet" href="file:///${ep}">
<link rel="stylesheet" href="file:///${tok}">
<link rel="stylesheet" href="file:///${app}">
</head><body>
<div class="el-dialog" id="dlg">dialog</div>
<div class="el-drawer" id="drw">drawer</div>
<div class="el-popper is-light" id="pop">popper</div>
</body></html>`
fs.writeFileSync('D:/IdeaProjects/kk-design-system/scripts/_harness.html', html)

const browser = await chromium.launch({ executablePath: 'C:/Users/qink3/AppData/Local/ms-playwright/chromium-1255/chrome-win64/chrome.exe' })
const page = await browser.newPage()
await page.goto('file:///D:/IdeaProjects/kk-design-system/scripts/_harness.html')
const res = await page.evaluate(() => {
  const g = (id, sel, prop) => {
    const el = document.getElementById(id)
    return getComputedStyle(el, sel || null).getPropertyValue(prop).trim()
  }
  return {
    dialogBg: g('dlg', null, 'background-color'),
    dialogShadow: g('dlg', null, 'box-shadow').slice(0, 40),
    dialogBackdrop: g('dlg', null, 'backdrop-filter'),
    drawerBg: g('drw', null, 'background-color'),
    popperBg: g('pop', null, 'background-color'),
    popperBorder: g('pop', null, 'border-top-color'),
  }
})
console.log(JSON.stringify(res, null, 1))
await browser.close()
