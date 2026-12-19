import { ref, computed, onMounted, onBeforeUnmount } from 'vue'
import { useRouter } from 'vue-router'
import { useUserStore } from '@/stores/user'
import { filterImplementedMenus } from '@/router/dynamic'
import { loadEntityCommands } from './useEntityCommands'

export interface CommandItem {
  id: string
  title: string
  path: string
  icon?: string
  category: string
  description?: string
  action?: () => void
  shortcut?: string
  keywords?: string
}

export type HighlightIndices = number[]

const opened = ref(false)
const keyword = ref('')
const activeIndex = ref(0)
const lastExecuted = ref<{ title: string; at: number } | null>(null)

const RECENT_KEY = 'cmd-palette-recent-v2'
const FREQ_KEY = 'cmd-palette-freq-v2'
const MAX_RECENT = 50

function loadJson<T>(key: string, fallback: T): T {
  try {
    const raw = localStorage.getItem(key)
    return raw ? (JSON.parse(raw) as T) : fallback
  } catch {
    return fallback
  }
}

function saveJson(key: string, value: unknown) {
  try {
    localStorage.setItem(key, JSON.stringify(value))
  } catch {
    /* 配额满等异常静默 */
  }
}

const recentIds = ref<string[]>(loadJson<string[]>(RECENT_KEY, []))
const freqMap = ref<Record<string, number>>(loadJson<Record<string, number>>(FREQ_KEY, {}))

function recordExecution(cmd: CommandItem) {
  recentIds.value = [cmd.id, ...recentIds.value.filter((id) => id !== cmd.id)].slice(0, MAX_RECENT)
  freqMap.value[cmd.id] = (freqMap.value[cmd.id] || 0) + 1
  lastExecuted.value = { title: cmd.title, at: Date.now() }
  saveJson(RECENT_KEY, recentIds.value)
  saveJson(FREQ_KEY, freqMap.value)
}

function timeAgo(ts: number): string {
  const sec = Math.floor((Date.now() - ts) / 1000)
  if (sec < 60) return '刚刚'
  const min = Math.floor(sec / 60)
  if (min < 60) return `${min} 分钟前`
  const hr = Math.floor(min / 60)
  if (hr < 24) return `${hr} 小时前`
  return `${Math.floor(hr / 24)} 天前`
}

export function fuzzyMatch(query: string, text: string): { score: number; indices: number[] } {
  if (!query) return { score: 0, indices: [] }
  if (!text) return { score: -1, indices: [] }
  const q = query.toLowerCase()
  const t = text.toLowerCase()
  const indices: number[] = []
  let score = 0
  let ti = 0
  let prevHit = -2
  for (let qi = 0; qi < q.length; qi++) {
    const ch = q[qi]
    let found = -1
    while (ti < t.length) {
      if (t[ti] === ch) {
        const isBoundary = ti === 0 || /[\s\-_/·.]/.test(t[ti - 1])
        found = ti
        score += isBoundary ? 8 : ti - 1 === prevHit ? 5 : 1
        break
      }
      ti++
    }
    if (found === -1) return { score: -1, indices: [] }
    indices.push(found)
    prevHit = found
    ti = found + 1
  }
  score += Math.max(0, t.length - q.length) * 0.05
  return { score, indices }
}

type MatchField = 'title' | 'path' | 'description' | 'keywords'
interface ScoredHit {
  score: number
  indices: number[]
  field: MatchField
}

function matchCommand(cmd: CommandItem, q: string): ScoredHit | null {
  const t = fuzzyMatch(q, cmd.title)
  if (t.score >= 0) return { ...t, field: 'title' }
  const p = fuzzyMatch(q, cmd.path)
  if (p.score >= 0) return { ...p, score: p.score + 6, indices: [], field: 'path' }
  const d = fuzzyMatch(q, cmd.description || '')
  if (d.score >= 0) return { ...d, score: d.score + 6, indices: [], field: 'description' }
  const k = fuzzyMatch(q, cmd.keywords || '')
  if (k.score >= 0) return { ...k, score: k.score + 3, indices: [], field: 'keywords' }
  return null
}

type MenuNode = Record<string, unknown> & { children?: MenuNode[] }

function flattenMenus(nodes: MenuNode[], result: CommandItem[] = [], parentTitle = ''): CommandItem[] {
  nodes = filterImplementedMenus(
    nodes as unknown as Parameters<typeof filterImplementedMenus>[0]
  ) as unknown as MenuNode[]
  for (const node of nodes || []) {
    if (!node) continue
    const title = (node.title as string) || (node.name as string) || (node.menuName as string) || ''
    const path = (node.path as string) || ''
    const menuType = (node.menuType as string) || ''
    const isLeaf = !node.children?.length || menuType === 'C'
    if (isLeaf && path && title) {
      const meta = node.meta as Record<string, unknown> | undefined
      result.push({
        id: `menu-${node.id ?? path}`,
        title,
        path,
        icon: (meta?.icon as string) || (node.icon as string),
        category: parentTitle || '页面',
        description: path,
      })
    }
    if (node.children?.length) {
      flattenMenus(node.children, result, title)
    }
  }
  return result
}

const QUICK_ACTIONS: CommandItem[] = [
  { id: 'qa-home', title: '回到首页', path: '/home', icon: 'HomeFilled', category: '快捷操作' },
  { id: 'qa-strategy', title: '策略管理', path: '/quant/strategy', icon: 'Document', category: '快捷操作' },
  { id: 'qa-backtest', title: '回测任务', path: '/quant/backtest', icon: 'DataAnalysis', category: '快捷操作' },
  { id: 'qa-monitor', title: '实时监控', path: '/quant/monitor', icon: 'Monitor', category: '快捷操作' },
]

const commands = ref<CommandItem[]>([])
/** 实时实体命令（策略/实例/回测/研报），异步加载，失败回退空 */
const entityCommands = ref<CommandItem[]>([])

function rebuildCommands(menuTree: unknown[]) {
  const menuItems = flattenMenus(menuTree as MenuNode[])
  const seen = new Set<string>()
  commands.value = [...QUICK_ACTIONS, ...menuItems].filter((cmd) => {
    if (seen.has(cmd.path)) return false
    seen.add(cmd.path)
    return true
  })
}

/** 拉取实体源；隔离失败，拿到后并入命令集合并重算 */
async function refreshEntities() {
  try {
    entityCommands.value = await loadEntityCommands()
  } catch {
    entityCommands.value = []
  }
  recompute()
}

interface ScoredItem {
  cmd: CommandItem
  indices: number[]
  field: MatchField
}

const scoredResults = ref<ScoredItem[]>([])

function recompute() {
  const q = keyword.value.trim()
  // 静态菜单/快捷命令 + 实时实体命令，按 id 合并去重（实体共享列表路径，不按 path 去重）
  const seenId = new Set<string>()
  const list: CommandItem[] = []
  for (const cmd of [...commands.value, ...entityCommands.value]) {
    if (seenId.has(cmd.id)) continue
    seenId.add(cmd.id)
    list.push(cmd)
  }
  if (!q) {
    const recentSet = new Set(recentIds.value)
    const recent = list
      .filter((c) => recentSet.has(c.id))
      .sort((a, b) => recentIds.value.indexOf(a.id) - recentIds.value.indexOf(b.id))
      .slice(0, 5)
    const seen = new Set(recent.map((c) => c.id))
    const rest = list.filter((c) => !seen.has(c.id)).slice(0, 12)
    scoredResults.value = [...recent, ...rest].map((cmd) => ({ cmd, indices: [], field: 'title' as const }))
    return
  }
  const freq = freqMap.value
  const recentIdx = (id: string) => {
    const i = recentIds.value.indexOf(id)
    return i === -1 ? recentIds.value.length : i
  }
  const scored: (ScoredItem & { rank: number })[] = []
  for (const cmd of list) {
    const m = matchCommand(cmd, q.toLowerCase())
    if (!m) continue
    const f = freq[cmd.id] || 0
    const recency = 1 / (1 + recentIdx(cmd.id))
    const rank = m.score * 0.6 - f * 0.25 * 8 - recency * 0.15 * 8
    scored.push({ cmd, indices: m.indices, field: m.field, rank })
  }
  scored.sort((a, b) => a.rank - b.rank || (freq[b.cmd.id] || 0) - (freq[a.cmd.id] || 0))
  scoredResults.value = scored.slice(0, 30).map(({ cmd, indices, field }) => ({ cmd, indices, field }))
}

const filteredCommands = computed<CommandItem[]>(() => scoredResults.value.map((s) => s.cmd))

function highlightIndices(cmd: CommandItem): number[] {
  const hit = scoredResults.value.find((s) => s.cmd.id === cmd.id)
  return hit && hit.field === 'title' ? hit.indices : []
}

export function useCommandPalette() {
  const router = useRouter()
  const userStore = useUserStore()

  function execute(cmd: CommandItem) {
    if (!cmd) return
    recordExecution(cmd)
    close()
    if (cmd.action) {
      cmd.action()
      return
    }
    if (!cmd.path) return
    router.push(cmd.path).catch(() => {})
  }

  function open() {
    opened.value = true
    keyword.value = ''
    activeIndex.value = 0
    rebuildCommands(userStore.menuTree as unknown[])
    recompute()
    void refreshEntities()
  }

  function close() {
    opened.value = false
  }

  function toggle() {
    if (opened.value) close()
    else open()
  }

  function executeActive() {
    const cmd = filteredCommands.value[activeIndex.value]
    if (cmd) execute(cmd)
  }

  function moveActive(delta: number) {
    const len = filteredCommands.value.length
    if (!len) return
    activeIndex.value = (activeIndex.value + delta + len) % len
  }

  function moveFirst() {
    activeIndex.value = 0
  }

  function moveLast() {
    activeIndex.value = Math.max(0, filteredCommands.value.length - 1)
  }

  function onKeydown(e: KeyboardEvent) {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
      e.preventDefault()
      toggle()
      return
    }
    // Esc 兜底：焦点不在输入框（例如点过结果列表、点了空处）时也要能关掉，
    // 否则遮罩会一直盖在页面上，任何点击都被拦掉。
    if (e.key === 'Escape' && opened.value) {
      e.preventDefault()
      close()
    }
  }

  onMounted(() => {
    rebuildCommands(userStore.menuTree as unknown[])
    recompute()
    void refreshEntities()
    window.addEventListener('keydown', onKeydown)
  })
  onBeforeUnmount(() => {
    window.removeEventListener('keydown', onKeydown)
  })

  return {
    opened,
    keyword,
    activeIndex,
    filteredCommands,
    scoredResults,
    lastExecuted,
    timeAgo,
    highlightIndices,
    recompute,
    open,
    close,
    toggle,
    execute,
    executeActive,
    moveActive,
    moveFirst,
    moveLast,
  }
}