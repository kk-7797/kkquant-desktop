import fs from 'node:fs'
import { chromium } from 'playwright'

const ep = 'D:/IdeaProjects/kkquant-desktop/kkquant-desktop/node_modules/element-plus/dist/index.css'
const base = [
  'file:///' + ep,
  'file:///D:/IdeaProjects/kk-design-system/scripts/_t.css',
  'file:///D:/IdeaProjects/kk-design-system/scripts/_t2.css',
  'file:///D:/IdeaProjects/kk-design-system/scripts/_term.css',
  'file:///D:/IdeaProjects/kk-design-system/scripts/_relay.css',
]

const body = `
<div class="el-popper is-light symbol-popper" id="sp"><div class="el-popper__arrow"></div>symbol-popper</div>
<div class="el-popper is-light relay-checklist-popover" id="rp"><div class="el-popper__arrow"></div>relay</div>
<div class="el-dialog" id="dlg">d</div>
<div class="el-popper is-light" id="pop">popper</div>
`
const html = (links) => `<!doctype html><html data-theme="dark"><head><meta charset="utf-8">
${links.map((l) => `<link rel="stylesheet" href="${l}">`).join('\n')}
</head><body>${body}</body></html>`

const browser = await chromium.launch({ executablePath: 'C:/Users/qink3/AppData/Local/ms-playwright/chromium-1255/chrome-win64/chrome.exe' })
const out = {}
for (const [name, links] of [['epOnly', ['file:///' + ep]], ['withApp', base]]) {
  const f = 'D:/IdeaProjects/kkquant-desktop/kkquant-desktop/.tmp-tools/h-' + name + '.html'
  fs.writeFileSync(f, html(links))
  const p = await browser.newPage()
  await p.goto('file:///' + f)
  out[name] = await p.evaluate(() => {
    const cs = (id, prop, pseudo) => getComputedStyle(document.getElementById(id), pseudo || null).getPropertyValue(prop).trim()
    return {
      spBg: cs('sp', 'background-color'),
      spArrowBefore: cs('sp', 'border-top-color', '.el-popper__arrow::before'),
      relayArrowBefore: cs('rp', 'border-top-color', '.el-popper__arrow::before'),
      dialogBg: cs('dlg', 'background-color'),
      popBg: cs('pop', 'background-color'),
    }
  })
  await p.close()
}
console.log(JSON.stringify(out, null, 1))
await browser.close()
