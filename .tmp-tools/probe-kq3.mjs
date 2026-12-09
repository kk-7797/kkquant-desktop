import fs from 'node:fs'
import path from 'node:path'
import { execFileSync } from 'node:child_process'
import { chromium } from 'playwright'

const root = 'D:/IdeaProjects/kkquant-desktop/kkquant-desktop'
const tmp = root + '/.tmp-tools'
const ep = root + '/node_modules/element-plus/dist/index.css'

function styleCssOf(rel) {
  const t = fs.readFileSync(path.join(root, rel), 'utf8')
  const blocks = [...t.matchAll(/<style([^>]*)>([\s\S]*?)<\/style>/g)]
    .filter((m) => m[2].includes('symbol-popper') || m[2].includes('relay-checklist-popover') || m[2].includes('pause-active') || m[2].includes('form-hint'))
    .map((m) => m[2])
  const src = path.join(tmp, 'x.scss')
  fs.writeFileSync(src, blocks.join('\n'))
  const out = path.join(tmp, 'x.css')
  execFileSync('node', [root + '/node_modules/sass/sass.js', '--no-source-map', '--load-path=src', src, out], { cwd: root })
  return out.replace(/\\/g, '/')
}

const termCss = styleCssOf('src/views/quant/instance/Terminal.vue')
const relayCss = styleCssOf('src/components/business/relay/RelayChecklistCard.vue')
console.log('提取:', termCss.split('/').pop(), fs.statSync(termCss).size, 'B |', relayCss.split('/').pop(), fs.statSync(relayCss).size, 'B')

const base = [
  'file:///' + ep,
  'file:///D:/IdeaProjects/kk-design-system/scripts/_t.css',
  'file:///D:/IdeaProjects/kk-design-system/scripts/_t2.css',
  'file:///' + termCss,
  'file:///' + relayCss,
]

const body = `
<div class="el-popper is-light symbol-popper" id="sp"><div class="el-popper__arrow"></div>symbol-popper</div>
<div class="el-popper is-light relay-checklist-popover" id="rp"><div class="el-popper__arrow"></div>relay</div>
<div class="el-dialog" id="dlg">d</div>
<div class="el-drawer" id="drw">w</div>
<div class="el-popper is-light" id="pop">popper</div>
`

function pageWith(links) {
  return `<!doctype html><html data-theme="dark"><head><meta charset="utf-8">
${links.map((l) => `<link rel="stylesheet" href="${l}">`).join('\n')}
</head><body>${body}</body></html>`
}

const browser = await chromium.launch({ executablePath: 'C:/Users/qink3/AppData/Local/ms-playwright/chromium-1255/chrome-win64/chrome.exe' })
const out = {}
for (const [name, links] of [['epOnly', ['file:///' + ep]], ['epPlusApp', base]]) {
  const f = tmp + '/h-' + name + '.html'
  fs.writeFileSync(f, pageWith(links))
  const p = await browser.newPage()
  await p.goto('file:///' + f.replace(/\\/g, '/'))
  out[name] = await p.evaluate(() => {
    const cs = (id, prop, pseudo) => getComputedStyle(document.getElementById(id), pseudo || null).getPropertyValue(prop).trim()
    return {
      symbolPopperBg: cs('sp', 'background-color'),
      symbolArrow: cs('sp', 'border-top-color', '.el-popper__arrow') + ' / before:' + cs('sp', 'border-top-color', '.el-popper__arrow::before'),
      relayArrow: cs('rp', 'border-top-color', '.el-popper__arrow') + ' / before:' + cs('rp', 'border-top-color', '.el-popper__arrow::before'),
      dialogBg: cs('dlg', 'background-color'),
      drawerBg: cs('drw', 'background-color'),
      popBg: cs('pop', 'background-color'),
    }
  })
  await p.close()
}
console.log(JSON.stringify(out, null, 1))
await browser.close()
