import fs from 'fs'
const j = JSON.parse(fs.readFileSync('prof.json', 'utf8'))
const code = j.code, fn = j.functions, scripts = j.scripts
const nm = (id) => {
  if (id == null) return '<null>'
  const f = fn[id]
  if (!f) return 'fn#' + id
  const c = code[f.entry]
  if (!c) return 'code#' + f.entry
  const sc = scripts[c.script] || {}
  const base = (sc.name || '').split(/[\\/]/).pop()
  return (c.name || '?') + ' @' + base
}
const leaves = new Map(), stems = new Map()
for (const t of j.ticks) {
  const st = (t.s || []).filter((x) => x != null)
  if (!st.length) continue
  const leaf = nm(st[st.length - 1])
  leaves.set(leaf, (leaves.get(leaf) || 0) + 1)
  for (const id of st.slice(0, 8)) {
    const k = nm(id)
    stems.set(k, (stems.get(k) || 0) + 1)
  }
}
console.log('ticks=' + j.ticks.length)
console.log('\n== 叶子热点 ==')
console.log([...leaves.entries()].sort((a, b) => b[1] - a[1]).slice(0, 15).map((e) => e[1] + '  ' + e[0]).join('\n'))
console.log('\n== 调用链热点 ==')
console.log([...stems.entries()].sort((a, b) => b[1] - a[1]).slice(0, 20).map((e) => e[1] + '  ' + e[0]).join('\n'))
// 找一条最长栈，打印完整链
let longest = []
for (const t of j.ticks) { const st = (t.s || []).filter((x) => x != null); if (st.length > longest.length) longest = st }
console.log('\n== 最长栈 ==')
console.log(longest.slice(-20).reverse().map(nm).join('\n'))
