<!--
  渐进披露看板（docs/demo/新手友好重构/03-渐进披露看板.html 落地）

  和 01 向导的分工：向导解决「第一次进来不知道选什么」，这张看板解决「每天打开先看什么」。
  设计要点：
  - 顶部阶段条讲清楚自己在哪个阶段、下一步什么时候解锁（避免状态概念并行）
  - 只把「今天最重要的一件事」摊开，其余（持仓/策略/复盘/设置）折叠起来
  - 所有数字都来自本机引擎；引擎没起来时给修复入口，不摆空卡片
-->
<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import {
  getLocalPaperCanGoLive,
  listLocalAdvice,
  listLocalStrategies,
  getLocalPaperSummaryTyped,
  type LocalAdvice,
  type LocalPaperSummary,
  type LocalStrategy
} from '@/api/modules/local'
import { resolveLiveGate, strategyStatusText, type PaperGateLike } from '@/utils/live-gate'
import {
  BOARD_SNAPSHOT_KEY,
  parseBoardSnapshot,
  serializeBoardSnapshot,
  snapshotClock
} from '@/utils/board-snapshot'
import { useEngineStatus } from '@/composables/useEngineStatus'

const router = useRouter()

// B5：health/trust 由全局单例统一轮询，本页只订阅
const engine = useEngineStatus()
const health = engine.health
const trust = engine.trust
const advices = ref<LocalAdvice[]>([])
/** B2：这里必须是用户真实策略库（listLocalStrategies），不是内置回测策略名 */
const strategies = ref<LocalStrategy[]>([])
const paperGate = ref<PaperGateLike | null>(null)
const paper = ref<LocalPaperSummary | null>(null)
const loading = ref(true)
const loadError = ref('')
const engineOk = ref<boolean | null>(null)
/** 引擎未就绪（冷启动或断线重连的 10–25s 窗口）时，0 值不是"没有"，
 *  一律显示「连接中…」，避免把 0 个策略 / 0.00 资金读成数据丢失 */
const engineReady = computed(() => engineOk.value === true)
/** 冷启动宽限期：引擎还在拉起时，「未连接」应显示为「启动中」，别当故障 */
const engineWarming = engine.warming
/** 上一次成功读到的看板快照：先出数再校准，不让整页空转「读取中…」 */
const snapshotAt = ref<number | null>(null)
const calibrating = ref(false)
/** 有快照就能直接渲染数字（引擎状态只决定「要不要提示重连」，不该拦住旧数据） */
const dataReady = computed(() => engineReady.value || snapshotAt.value !== null)

interface BoardData {
  paper: LocalPaperSummary | null
  strategies: LocalStrategy[]
  advices: LocalAdvice[]
  paperGate: PaperGateLike | null
}

function readSnapshot(): boolean {
  try {
    const snap = parseBoardSnapshot<BoardData>(sessionStorage.getItem(BOARD_SNAPSHOT_KEY))
    if (!snap?.data) return false
    paper.value = snap.data.paper ?? null
    strategies.value = snap.data.strategies ?? []
    advices.value = snap.data.advices ?? []
    paperGate.value = snap.data.paperGate ?? null
    snapshotAt.value = snap.at
    return true
  } catch {
    return false
  }
}

function writeSnapshot(): void {
  try {
    const data: BoardData = {
      paper: paper.value, strategies: strategies.value,
      advices: advices.value, paperGate: paperGate.value
    }
    sessionStorage.setItem(BOARD_SNAPSHOT_KEY, serializeBoardSnapshot(data))
    snapshotAt.value = Date.now()
  } catch {
    /* 隐私模式 / 配额满：拿不到快照就退回原来的等待态 */
  }
}

const snapshotTime = snapshotClock
/** hero 卡被「稍后再说」收起来的本地状态（不落盘，刷新即回到默认） */
const heroHidden = ref(false)

/* —————————————— 数据 —————————————— */
async function load() {
  // B5：health/trust 已从单例读取，这里只拉本页独有的建议/策略/模拟盘/门槛数据
  calibrating.value = snapshotAt.value !== null
  const [g, a, s, p] = await Promise.allSettled([
    getLocalPaperCanGoLive({ min_days: 20 }),
    listLocalAdvice({ status: 'proposed' }),
    listLocalStrategies(),
    getLocalPaperSummaryTyped()
  ])

  engineOk.value = engine.engineOnline.value
  const failed: string[] = []
  const reasonOf = (r: PromiseRejectedResult) => {
    const e = r.reason as { response?: { data?: { msg?: string } }; message?: string } | null
    return e?.response?.data?.msg || e?.message || '请求异常'
  }
  if (g.status === 'fulfilled') paperGate.value = g.value as PaperGateLike
  else { paperGate.value = null; failed.push(`模拟盘转实盘门槛（${reasonOf(g)}）`) }
  if (a.status === 'fulfilled') advices.value = a.value.items ?? []
  else { advices.value = []; failed.push(`待确认建议（${reasonOf(a)}）`) }
  if (s.status === 'fulfilled') strategies.value = s.value.items ?? []
  else { strategies.value = []; failed.push(`本机策略库（${reasonOf(s)}）`) }
  if (p.status === 'fulfilled') paper.value = p.value
  else { paper.value = null; failed.push(`模拟盘概览（${reasonOf(p)}）`) }
  loadError.value = failed.length ? `部分数据读取失败：${failed.join('、')}` : ''

  // 至少有两项读回来才写快照：全挂时不把空数据存成「上次的样子」
  if ([g, a, s, p].filter((r) => r.status === 'fulfilled').length >= 2) writeSnapshot()
  loading.value = false
  calibrating.value = false
}

// B5：单例每次刷新后跟随引擎状态；冷启动「还没起来」由单例的指数退避接管，
// 不再用本页 3s 定时器重复打 /api/health。
watch(
  () => engine.lastUpdatedAt.value,
  () => {
    engineOk.value = engine.engineOnline.value
  }
)

onMounted(() => {
  // 没走过三步向导就直接进看板，等于跳过了"选练手方式/数据存哪"这两个决定：
  // 先送回 /start，用户点「跳过引导」也会写标记，所以这里不会死循环。
  try {
    if (!localStorage.getItem('kk-onboarding-done')) {
      router.replace('/start').catch(() => {})
      return
    }
  } catch {
    /* localStorage 不可用（隐私模式）：直接进看板 */
  }
  // 先出上次的快照（5 分钟内有效），再让 load() 后台校准：
  // 切模式 / 冷启后不必整页空转「连接中…」
  if (readSnapshot()) loading.value = false
  void load()
})
onUnmounted(() => engine.dispose())

/* —————————————— 派生 —————————————— */
/** B14：进度条百分比，缺数据时按 0 处理，分母为 0 也算满 */
function trustRatio(value: number | null | undefined, need: number | null | undefined): number {
  const n = typeof value === 'number' && Number.isFinite(value) ? value : 0
  const d = typeof need === 'number' && Number.isFinite(need) && need > 0 ? need : 1
  return Math.max(0, Math.min(100, Math.round((n / d) * 100)))
}

function money(v: number | null | undefined): string {
  const n = typeof v === 'number' && Number.isFinite(v) ? v : 0
  return n.toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
}

const greeting = computed(() => {
  const hour = new Date().getHours()
  if (hour < 11) return '早上好'
  if (hour < 18) return '下午好'
  return '晚上好'
})

const marketOnline = computed(() => health.value?.market?.online === true)

const holdings = computed(() => {
  const positions = paper.value?.positions ?? {}
  const cost = Object.values(positions).reduce((sum, p) => sum + (p.qty ?? 0) * (p.avg_cost ?? 0), 0)
  return Object.entries(positions)
    .map(([symbol, p]) => {
      const amount = (p.qty ?? 0) * (p.avg_cost ?? 0)
      return {
        symbol,
        qty: p.qty ?? 0,
        avgCost: p.avg_cost ?? 0,
        amount,
        pct: cost > 0 ? (amount / cost) * 100 : 0
      }
    })
    .sort((a, b) => b.pct - a.pct)
})

const holdingCount = computed(() => holdings.value.length)
const pendingCount = computed(() => advices.value.length)
/** 占比最高的一只（hero 优先讲它） */
const topHolding = computed(() => holdings.value[0] ?? null)

/**
 * 术语解释：只解释首屏真会出现的 4 个词，长句放 title（鼠标悬停/读屏都能拿到），
 * 不在卡片里再堆一段说明。拿不到解释的标签返回空串，模板据此不画问号。
 */
const TERM_TIPS: Record<string, string> = {
  '单只占比（参考上限 30.00%）':
    '30% 是给新手的经验参考线，不是引擎的硬限制：超过只会被标成「单只偏重」并提醒你，不会拦住交易。',
  信任等级:
    'L0→L3 是逐步放开权限的阶梯：按运行天数、建议样本、胜率三项达标后，才能申请更高等级与实盘。',
  当前持仓只数: '按持仓成本口径统计，同一标的多笔买入合并成一只。',
  已有策略: '本机策略库里的份数；重命名或复制算新的一份。',
  当前待确认: '策略给出、但还没被你同意或拒绝的建议；放着不管不会自动执行。',
  建议数量: '策略这次算出的股数，按整数股提交，不一定全部成交。',
  参考价: '策略算这只票时的参考价格；真正成交价以当时行情为准。'
}
function termTip(label: string): string {
  return TERM_TIPS[label] ?? ''
}

const focusAdvice = computed(() => {
  if (!advices.value.length) return null
  // 有持仓提醒（单只偏重）先讲持仓；否则讲最新一条建议
  if (topHolding.value && topHolding.value.pct >= 30) return null
  return advices.value[0]
})

interface HeroMetric {
  v: string
  l: string
  tone?: 'warn' | 'up' | 'down'
}
interface HeroView {
  kind: 'advice' | 'holding' | 'empty'
  tag: string
  title: string
  metrics: HeroMetric[]
  explain: string
  how: string[]
  primary: string
  secondary: string
}

const hero = computed<HeroView>(() => {
  if (focusAdvice.value) {
    const a = focusAdvice.value
    const dir = a.side === 'sell' ? '卖出' : '买入'
    return {
      kind: 'advice' as const,
      tag: '待你确认 · 优先级高',
      title: `${dir} ${a.symbol}${a.qty ? ` ${a.qty} 股` : ''}，策略已经算好`,
      metrics: [
        { v: `${a.qty} 股`, l: '建议数量' },
        { v: a.price_ref != null ? `¥${money(a.price_ref)}` : '—', l: '参考价' },
        { v: `${pendingCount.value} 条`, l: '当前待确认' }
      ],
      explain:
        a.thesis?.trim() ||
        '白话解释：这条建议来自你自己的策略规则，需要你确认后才会进入执行流程；模拟盘里确认不会扣真钱。',
      how: [
        '方案一：先看右侧「等你拍板」，觉得合理就同意（模拟盘只记账，不碰真钱）。',
        '方案二：不确定就先点「再想想」，它会留在台账里，复盘时能看到后续走势。'
      ],
      primary: '去处理这条建议',
      secondary: '稍后再说'
    }
  }
  if (topHolding.value && topHolding.value.pct >= 30) {
    const t = topHolding.value
    return {
      kind: 'holding' as const,
      tag: '持仓提醒 · 优先级高',
      title: `${t.symbol} 占持仓成本 ${t.pct.toFixed(2)}%，单只偏重`,
      metrics: [
        { v: `${t.pct.toFixed(2)}%`, l: '单只占比（参考上限 30.00%）', tone: 'warn' as const },
        { v: `${t.qty} 股`, l: '持仓数量' },
        { v: `${holdingCount.value} 只`, l: '当前持仓只数' }
      ],
      explain:
        '白话解释：一只股票在账户里占比过高，它涨的时候你赚得多，跌的时候亏得也多。一般建议把单只股票控制在两到三成以内，避免账户被一只股票牵着走。',
      how: [
        '方案一：让 AI 按你的想法写一条减仓规则，先在模拟盘里跑，看看占比能不能降下来。',
        '方案二：先不动，继续观察 2–3 个交易日，看价格走势再决定。'
      ],
      primary: '让 AI 给减仓建议',
      secondary: '稍后再说'
    }
  }
  return {
    kind: 'empty' as const,
    tag: '入门引导',
    title: holdingCount.value ? '今天没有需要你拍板的事' : '还没有开始第一次练习',
    metrics: [
      { v: dataReady.value ? `${holdingCount.value} 只` : '读取中…', l: '当前持仓只数' },
      { v: dataReady.value ? `${strategies.value.length} 个` : '读取中…', l: '已有策略' },
      { v: trust.value?.current_level ?? 'L0', l: '信任等级' }
    ],
    explain: holdingCount.value
      ? '白话解释：策略今天没有算出新的买卖点，账户保持原样就是正常状态。想找点事做，可以让 AI 检查一遍持仓风险。'
      : '白话解释：模拟盘还是空的。先让 AI 按你的想法写一个示例策略，用历史行情跑一遍，再决定要不要在模拟盘里执行。',
    how: [
      '方案一：和策略助手聊一句，让它写一个均线策略（示例策略不影响真实账户）。',
      '方案二：先去策略库看模板，选一个自己能理解的，再改成自己的参数。'
    ],
    primary: '让 AI 帮我写第一个策略',
    secondary: '稍后再说'
  }
})

/** hero 里的「白话解释」默认只露首句，想看整段自己展开：首屏不再一次压四五行字 */
const heroExplainOpen = ref(false)
watch(hero, () => { heroExplainOpen.value = false })
const heroExplainParts = computed(() => {
  const body = (hero.value.explain || '').replace(/^白话解释：/, '').trim()
  const idx = body.indexOf('。')
  if (idx < 0) return { lead: body, rest: '' }
  return { lead: body.slice(0, idx + 1), rest: body.slice(idx + 1).trim() }
})

const phaseText2 = computed(() => {
  const parts: string[] = []
  parts.push(`${holdingCount.value} 只持仓`)
  if (pendingCount.value > 0) parts.push(`${pendingCount.value} 条建议待确认`)
  else parts.push('暂无待确认建议')
  return parts.join(' · ')
})

const trustSamples = computed(() => {
  const t = trust.value
  if (!t) return '样本 —'
  return `样本 ${t.samples ?? 0} / ${t.samples_needed ?? 0}`
})

/**
 * B3：阶段 3 只认真实门槛（信任 can_upgrade + 模拟 can_go_live），
 * 测试版关锁 DISABLE_ALL_LOCKS 只影响引擎放行，不再直出「已解锁实盘」。
 */
const liveGate = computed(() =>
  resolveLiveGate({ trust: trust.value, paperGate: paperGate.value, liveRunning: false })
)

/* —————————————— 跳转 —————————————— */
function go(path: string) {
  router.push(path).catch(() => {})
}
function onHeroPrimary() {
  // 有具体要拍板的建议时直接落到工作台的确认弹层：那边才有 nonce + PIN 的二次确认，
  // 先跳对话页再点「同意」等于多绕一步（2026-12-01 真机）。
  const advice = focusAdvice.value
  if (advice) {
    go(`/workbench?advice=${encodeURIComponent(advice.id)}`)
    return
  }
  if (hero.value.kind === 'empty') {
    go('/standalone/chat-desk')
    return
  }
  if (hero.value.kind === 'holding') {
    go('/standalone/chat-desk')
    return
  }
  go('/standalone/chat-desk')
}
function onHeroSecondary() {
  heroHidden.value = true
}
defineExpose({ load })
</script>

<template>
  <div class="bk-scope board-page">
    <div class="board-inner">
      <!-- 阶段条 -->
      <section class="phase">
        <div class="phase-head">
          <h2>{{ greeting }}，先处理今天最重要的一件事</h2>
          <p>跟着阶段一步步来；当前处于模拟练习阶段，所有交易都在模拟盘里进行。</p>
        </div>
        <div class="phase-steps">
          <div class="ps done">
            <div class="ps-no">阶段 1 · 已完成</div>
            <b>学习认识</b>
            <span>已浏览行情与示例策略</span>
          </div>
          <div class="ps-link" />
          <div class="ps current">
            <div class="ps-no">阶段 2 · 进行中</div>
            <b>模拟练习</b>
            <span>{{ phaseText2 }}</span>
          </div>
          <div class="ps-link" />
          <div
            class="ps"
            :class="{ locked: liveGate.locked, appliable: liveGate.state === 'appliable' }"
          >
            <div class="ps-no">阶段 3 · {{ liveGate.label }}</div>
            <b>谨慎实盘</b>
            <span>{{ liveGate.detail }}</span>
            <span class="ps-gate-line">信任：{{ liveGate.trustLines.days }}</span>
            <span class="ps-gate-line ps-gate-sub">{{ liveGate.trustLines.samples }}</span>
            <span class="ps-gate-line ps-gate-sub">{{ liveGate.trustLines.win }}</span>
            <span class="ps-gate-line">模拟：{{ liveGate.paperProgress }}</span>
          </div>
        </div>

        <div class="bk-chips status-row">
          <span class="bk-chip" :class="{ warn: !marketOnline, off: engineOk === false }">
            <i />
            {{ engineOk === null ? '正在连接引擎…' : engineOk === false ? (engineWarming ? '引擎启动中…' : '本机引擎未连接') : marketOnline ? '行情已连接（模拟盘）' : '行情未连接（仅本机数据）' }}
          </span>
          <span class="bk-chip" :class="{ warn: !dataReady }">
            <i />模拟盘现金 {{ dataReady ? money(paper?.cash) + ' 元' : '读取中…' }}
          </span>
          <span v-if="calibrating && snapshotAt" class="bk-chip muted">
            <i />上次 {{ snapshotTime(snapshotAt) }} · 正在校准
          </span>
          <span class="bk-chip" :class="{ warn: pendingCount > 0 }">
            <i />{{ pendingCount > 0 ? `${pendingCount} 条待确认` : '暂无待确认' }}
          </span>
        </div>
      </section>

      <section v-if="loadError" class="bk-card load-error" role="alert">
        <div>
          <b>部分数据没有读出来</b>
          <p>{{ loadError }}</p>
        </div>
        <button class="bk-btn" :disabled="loading" @click="load">{{ loading ? '重试中…' : '重试' }}</button>
      </section>

      <!-- 引擎没起来：给修复入口，而不是空看板 -->
      <section v-if="engineOk === false && engineWarming" class="bk-card engine-down engine-warm">
        <div>
          <b>正在启动本机引擎…</b>
          <p>首次启动要装 Python 依赖，通常 10–30 秒；连上后这里会自动恢复，不用去改环境设置。</p>
        </div>
      </section>

      <section v-if="engineOk === false && !engineWarming" class="bk-card engine-down">
        <div>
          <b>本机引擎还没连上</b>
          <p>策略、回测、模拟盘数据都来自本机引擎（127.0.0.1:18788）。已等超过 30 秒仍未连上，再按下面的入口排查。</p>
        </div>
        <button class="bk-btn" @click="go('/agent/settings')">去环境设置检查</button>
      </section>

      <!-- 今天最重要的一件事 -->
      <section v-if="!heroHidden" class="hero-card">
        <span class="hc-tag">{{ hero.tag }}</span>
        <h3>{{ hero.title }}</h3>
        <div class="hc-metrics">
          <div v-for="m in hero.metrics" :key="m.l" class="hc-metric">
            <div class="v" :class="m.tone">{{ m.v }}</div>
            <div class="l" :title="termTip(m.l)">
              {{ m.l }}<span v-if="termTip(m.l)" class="term-mark" aria-hidden="true">?</span>
            </div>
          </div>
        </div>
        <p class="hc-explain">
          <span>白话解释：{{ heroExplainParts.lead }}</span><span v-if="heroExplainOpen && heroExplainParts.rest">{{ heroExplainParts.rest }}</span>
          <button
            v-if="heroExplainParts.rest"
            class="text-link hc-explain-more"
            type="button"
            @click="heroExplainOpen = !heroExplainOpen"
          >
            {{ heroExplainOpen ? '收起' : '展开整段' }}
          </button>
        </p>
        <div class="hc-how">
          <div class="how-t">接下来可以怎么办</div>
          <p v-for="line in hero.how" :key="line">{{ line }}</p>
        </div>
        <div class="hc-actions">
          <button class="bk-btn primary" @click="onHeroPrimary">{{ hero.primary }}</button>
          <button class="bk-btn ghost" @click="onHeroSecondary">{{ hero.secondary }}</button>
          <!-- 首屏只讲一条，但徽标上的数是全部：这里必须给出「另外几条」的入口，
               否则用户点开工作台只看到 1 条，会以为剩下 4 条丢了（2026-12-01 反馈）。 -->
          <button
            v-if="pendingCount > 1"
            class="text-link"
            type="button"
            @click="go('/workbench?pending=1')"
          >
            查看全部 {{ pendingCount }} 条待确认 →
          </button>
        </div>
      </section>
      <section v-else class="bk-card hero-collapsed">
        <span>今天这件事已经收起来了。</span>
        <button class="text-link" @click="heroHidden = false">展开看看</button>
      </section>

      <!-- 折叠区：持仓 -->
      <details class="bk-fold">
        <summary>
          <span class="acc-t"><b>持仓一览</b><span>{{ dataReady ? `${holdingCount} 只 · 按持仓成本估算占比` : '读取中…' }}</span></span>
          <span class="bk-chev">▾</span>
        </summary>
        <div class="bk-fold-body">
          <div v-if="!holdings.length" class="empty">
            模拟盘还是空的。可以先让 AI 写一个策略，跑完回测再决定要不要买。
            <button class="bk-btn ghost sm" @click="go('/standalone/chat-desk')">和策略助手聊聊</button>
          </div>
          <template v-else>
            <div class="hold-row head"><span>标的</span><span>持仓</span><span>成本价</span><span>占比</span></div>
            <div v-for="h in holdings" :key="h.symbol" class="hold-row">
              <span class="nm">{{ h.symbol }}</span>
              <span class="num">{{ h.qty }} 股</span>
              <span class="num">¥{{ money(h.avgCost) }}</span>
              <span class="num" :class="{ warn: h.pct >= 30 }">{{ h.pct.toFixed(2) }}%</span>
            </div>
            <p class="fold-note">占比按持仓成本计算，不是实时市值；行情连上后可在模拟盘页看到市值口径。</p>
          </template>
        </div>
      </details>

      <!-- 折叠区：策略 -->
      <details class="bk-fold">
        <summary>
          <span class="acc-t"><b>策略库</b><span>{{ dataReady ? strategies.length + ' 个' : '读取中…' }}</span></span>
          <span class="bk-chev">▾</span>
        </summary>
        <div class="bk-fold-body">
          <div v-if="!dataReady" class="empty">策略库正在连接本机引擎，读完后自动显示。</div>
          <div v-else-if="!strategies.length" class="empty">
            还没有策略。让 AI 按你的想法写一个示例，再用历史行情跑回测看看效果。
            <button class="bk-btn ghost sm" @click="go('/standalone/chat-desk')">让 AI 帮我写策略</button>
          </div>
          <div v-else class="strat-list">
            <div v-for="s in strategies.slice(0, 5)" :key="s.id" class="strat-row">
              <div class="s-info">
                <b>{{ s.name }}</b>
                <div class="s-sub">{{ strategyStatusText(s.status) }} · 来自本机策略库</div>
              </div>
              <button class="bk-btn ghost sm" @click="go('/agent/backtest')">跑一次回测</button>
              <button class="bk-btn ghost sm" @click="go('/agent/strategy')">查看详情</button>
            </div>
          </div>
        </div>
      </details>

      <!-- 折叠区：复盘 -->
      <details class="bk-fold">
        <summary>
          <span class="acc-t"><b>最近复盘</b><span>信任等级 {{ trust?.current_level ?? 'L0' }} · {{ trustSamples }}</span></span>
          <span class="bk-chev">▾</span>
        </summary>
        <div class="bk-fold-body">
          <div class="set-row"><span>当前等级 / 目标</span><b>{{ trust?.current_level ?? 'L0' }} → {{ trust?.target_level ?? 'L1' }}</b></div>
          <div class="set-row"><span>样本进度</span><b>{{ trustSamples }}</b></div>
          <!-- B14：两条细进度条；口径同时进 aria-label，读屏与键盘均可达 -->
          <div
            class="trust-bar"
            role="progressbar"
            aria-label="信任运行时长：按自然日累计，达标后可申请更高等级"
            :aria-valuemin="0"
            :aria-valuemax="trust?.days_needed ?? 14"
            :aria-valuenow="trust?.days_elapsed ?? 0"
            :aria-valuetext="`${trust?.days_elapsed ?? 0} / ${trust?.days_needed ?? 14} 天`"
            title="信任运行时长按自然日累计，达标后可申请更高等级"
          >
            <span>运行时长</span>
            <div class="tb-track">
              <div class="tb-fill" :style="{ width: `${trustRatio(trust?.days_elapsed, trust?.days_needed)}%` }" />
            </div>
            <b>{{ trust?.days_elapsed ?? 0 }}/{{ trust?.days_needed ?? 14 }} 天</b>
          </div>
          <div
            class="trust-bar"
            role="progressbar"
            aria-label="建议样本：按已结算的建议条数累计，达标后才认可胜率"
            :aria-valuemin="0"
            :aria-valuemax="trust?.samples_needed ?? 20"
            :aria-valuenow="trust?.samples ?? 0"
            :aria-valuetext="`${trust?.samples ?? 0} / ${trust?.samples_needed ?? 20} 条`"
            title="建议样本按已结算的建议条数累计，达标后才认可胜率"
          >
            <span>建议样本</span>
            <div class="tb-track">
              <div class="tb-fill" :style="{ width: `${trustRatio(trust?.samples, trust?.samples_needed)}%` }" />
            </div>
            <b>{{ trust?.samples ?? 0 }}/{{ trust?.samples_needed ?? 20 }}</b>
          </div>
          <!-- 口径：引擎返回的 win_rate / win_rate_needed 已是 0–100 百分数，不再乘 100 -->
          <div class="set-row"><span>胜率</span><b>{{ trust ? `${Number(trust.win_rate.toFixed(1))}% / 目标 ${Number(trust.win_rate_needed.toFixed(1))}%` : '—' }}</b></div>
          <p class="fold-note">
            白话解释：系统正在记录你每次判断的表现；样本足够、表现稳定后，才会逐步放开更大的操作权限。这一步是保护你，不是限制你。
          </p>
        </div>
      </details>

      <!-- 折叠区：账户与风险设置 -->
      <details class="bk-fold">
        <summary>
          <span class="acc-t"><b>账户与风险设置</b><span>模拟资金与交易上限</span></span>
          <span class="bk-chev">▾</span>
        </summary>
        <div class="bk-fold-body">
          <div class="set-row"><span>初始模拟资金</span><b>{{ dataReady ? money(paper?.initial_cash) + ' 元' : '读取中…' }}</b></div>
          <div class="set-row"><span>当前模拟盘现金</span><b>{{ dataReady ? money(paper?.cash) + ' 元' : '读取中…' }}</b></div>
          <div class="set-row"><span>成交笔数 / 交易天数</span><b>{{ dataReady ? `${paper?.trades ?? 0} 笔 / ${paper?.trading_days ?? 0} 天` : '读取中…' }}</b></div>
          <button class="bk-btn ghost sm" @click="go('/agent/settings')">打开设置</button>
        </div>
      </details>

      <!-- 找其他功能 -->
      <div class="board-footer">
        <button class="foot-item" @click="go('/agent/strategy')">策略库</button>
        <button class="foot-item" @click="go('/agent/backtest')">回测</button>
        <button class="foot-item" @click="go('/agent/paper')">模拟盘</button>
        <button class="foot-item" @click="go('/agent/ledger')">复盘台账</button>
        <button class="foot-item" @click="go('/agent/settings')">设置</button>
        <button class="foot-item" @click="go('/standalone/core-flow')">核心链路</button>
        <button class="foot-item accent" @click="go('/standalone/chat-desk')">对话优先工作台 →</button>
      </div>

      <p class="empty-hint">
        提示：模拟盘盈亏不涉及真实资金；行情不可用时看板只显示本机账本数据。
        <span v-if="loading">正在读取本机数据…</span>
      </p>
    </div>
  </div>
</template>

<style scoped>
.board-page {
  padding: 22px 24px 36px;
  min-height: 100%;
  overflow-y: auto;
}
.board-inner {
  max-width: 940px;
  margin: 0 auto;
}
/* 阶段条 */
.phase-head h2 {
  font-size: var(--kk-font-size-title);
  margin: 0 0 4px;
  color: var(--kk-text-primary);
}
.phase-head p {
  margin: 0 0 16px;
  color: var(--kk-text-secondary);
  font-size: var(--kk-font-size-body);
}
.phase-steps {
  display: flex;
  align-items: stretch;
  gap: 10px;
  margin-bottom: 14px;
}
.ps {
  flex: 1;
  background: var(--kk-bg-hover);
  border: 1px solid var(--kk-border);
  border-radius: var(--kk-radius-md);
  padding: 12px 14px;
  display: flex;
  flex-direction: column;
  gap: 3px;
}
.ps b {
  font-size: var(--kk-font-size-dense-lg);
  color: var(--kk-text-primary);
}
.ps span {
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-secondary);
}
.ps-no {
  font-family: var(--kk-font-mono);
  font-size: var(--kk-font-size-xs);
  color: var(--kk-text-tertiary);
  letter-spacing: 0.02em;
}
.ps.done {
  border-color: var(--kk-border);
  opacity: 0.85;
}
.ps.done .ps-no {
  color: var(--kk-price-down);
}
.ps.current {
  border-color: var(--kk-a-brand-340);
  background: var(--kk-a-brand-120);
}
.ps.current .ps-no {
  color: var(--kk-brand);
}
.ps.locked {
  opacity: 0.78;
}
.ps.appliable {
  border-color: var(--kk-a-brand-340);
  background: var(--kk-a-brand-120);
}
.ps.appliable .ps-no {
  color: var(--kk-brand);
}
.ps-gate-line.ps-gate-line {
  font-size: var(--kk-font-size-xs);
  color: var(--kk-text-tertiary);
  line-height: 1.5;
  overflow-wrap: anywhere;
}
/* 续行跟「运行时长」左对齐：跳过「信任：」三个字宽，别让三项挤成一句被拦腰截断 */
.ps-gate-sub {
  padding-left: 3em;
}
.ps-link {
  width: 22px;
  align-self: center;
  height: 1px;
  background: var(--kk-border);
  flex: none;
}
.status-row {
  margin-bottom: 18px;
}
/* 引擎未连接 */
.engine-down {
  padding: 16px 18px;
  display: flex;
  align-items: center;
  gap: 18px;
  justify-content: space-between;
  margin-bottom: 14px;
  border-color: var(--kk-a-xe5484d-300);
}
.engine-down b {
  font-size: var(--kk-font-size-dense-lg);
  color: var(--kk-text-primary);
}
.engine-down p {
  margin: 4px 0 0;
  font-size: var(--kk-font-size-dense-md);
  color: var(--kk-text-secondary);
}
/* 启动中：同一位置用中性金边而不是红边，避免首屏读成"坏了" */
.engine-warm {
  border-color: var(--kk-a-brand-340);
}
.engine-warm b::before {
  content: '';
  display: inline-block;
  width: 6px;
  height: 6px;
  margin-right: 8px;
  border-radius: 50%;
  background: var(--kk-brand);
  animation: warm-pulse 1.4s ease-in-out infinite;
}
@keyframes warm-pulse {
  0%, 100% { opacity: 0.35; }
  50% { opacity: 1; }
}
/* hero */
.hero-card {
  background: var(--kk-bg-hover);
  border: 1px solid var(--kk-a-brand-340);
  border-radius: var(--kk-radius-panel);
  padding: 20px 22px;
  display: flex;
  flex-direction: column;
  gap: 14px;
}
.hc-tag {
  font-size: var(--kk-font-size-xs);
  color: var(--kk-brand);
  border: 1px solid var(--kk-a-brand-340);
  border-radius: var(--kk-radius-half);
  padding: 1px 7px;
  align-self: flex-start;
}
.hero-card h3 {
  margin: 0;
  font-size: var(--kk-font-size-xl-plus);
  color: var(--kk-text-primary);
  line-height: 1.5;
}
.hc-metrics {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 10px;
}
.hc-metric {
  background: var(--kk-bg-content);
  border: 1px solid var(--kk-border);
  border-radius: var(--kk-radius-card-sm);
  padding: 12px 14px;
}
.hc-metric .v {
  font-family: var(--kk-font-mono);
  font-size: var(--kk-font-size-xl-plus);
  color: var(--kk-text-primary);
  font-variant-numeric: tabular-nums;
}
.hc-metric .v.warn {
  color: var(--kk-warn);
}
.hc-metric .v.up {
  color: var(--kk-price-up);
}
.hc-metric .v.down {
  color: var(--kk-price-down);
}
.hc-metric .l {
  font-size: var(--kk-font-size-dense-sm);
  color: var(--kk-text-tertiary);
  margin-top: 3px;
  cursor: help;
}
/* 术语问号：小号、不抢色，悬停出解释（title），键盘用户也能靠 title 拿到 */
.term-mark {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 13px;
  height: 13px;
  margin-left: 4px;
  border: 1px solid var(--kk-border);
  border-radius: 50%;
  font-size: var(--kk-font-size-3xs);
  font-style: normal;
  color: var(--kk-text-tertiary);
  vertical-align: 1px;
}
.hc-explain {
  margin: 0;
  font-size: var(--kk-font-size-body);
  color: var(--kk-text-secondary);
  line-height: 1.65;
}
.hc-explain-more {
  margin-left: 8px;
  font-size: var(--kk-font-size-sm);
  white-space: nowrap;
}
.hc-how {
  background: var(--kk-bg-content);
  border: 1px solid var(--kk-border);
  border-radius: var(--kk-radius-card-sm);
  padding: 12px 14px;
}
.how-t {
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-tertiary);
  margin-bottom: 6px;
}
.hc-how p {
  margin: 0 0 4px;
  font-size: var(--kk-font-size-dense-md);
  color: var(--kk-text-secondary);
}
.hc-actions {
  display: flex;
  gap: 10px;
  flex-wrap: wrap;
}
.hero-collapsed {
  padding: 14px 18px;
  display: flex;
  align-items: center;
  gap: 12px;
  font-size: var(--kk-font-size-dense-md);
  color: var(--kk-text-secondary);
}
.text-link {
  background: none;
  border: 0;
  color: var(--kk-brand);
  cursor: pointer;
  font-size: var(--kk-font-size-dense-md);
  padding: 0;
}
/* 折叠内容 */
.acc-t {
  display: flex;
  align-items: baseline;
  gap: 10px;
}
.acc-t b {
  color: var(--kk-text-primary);
}
.acc-t span {
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-tertiary);
}
.hold-row {
  display: grid;
  grid-template-columns: 1.4fr 1fr 1fr 1fr;
  gap: 8px;
  padding: 9px 0;
  border-bottom: 1px solid var(--kk-border);
  font-size: var(--kk-font-size-dense-md);
  align-items: center;
}
.hold-row.head {
  color: var(--kk-text-tertiary);
  font-size: var(--kk-font-size-dense-sm);
  padding-top: 0;
}
.hold-row:last-child {
  border-bottom: 0;
}
.hold-row .nm {
  color: var(--kk-text-primary);
}
.hold-row .num {
  font-family: var(--kk-font-mono);
  color: var(--kk-text-secondary);
  text-align: right;
}
.hold-row .num.warn {
  color: var(--kk-warn);
}
.fold-note {
  margin: 10px 0 0;
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-tertiary);
  line-height: 1.6;
}
.strat-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.strat-row {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 10px 0;
  border-bottom: 1px solid var(--kk-border);
}
.strat-row:last-child {
  border-bottom: 0;
}
.s-info {
  flex: 1;
  min-width: 0;
}
.s-info b {
  font-size: var(--kk-font-size-body);
  color: var(--kk-text-primary);
}
.s-sub {
  font-size: var(--kk-font-size-dense-sm);
  color: var(--kk-text-tertiary);
}
.empty {
  font-size: var(--kk-font-size-dense-md);
  color: var(--kk-text-secondary);
  display: flex;
  flex-direction: column;
  gap: 10px;
  align-items: flex-start;
}
.set-row {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  padding: 8px 0;
  border-bottom: 1px solid var(--kk-border);
  font-size: var(--kk-font-size-dense-md);
  color: var(--kk-text-secondary);
}
.set-row:last-child {
  border-bottom: 0;
}
.set-row b {
  color: var(--kk-text-primary);
  font-family: var(--kk-font-mono);
}
.trust-bar {
  display: grid;
  grid-template-columns: 72px 1fr 78px;
  align-items: center;
  gap: 10px;
  padding: 7px 0;
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-secondary);
}
.trust-bar b {
  font-family: var(--kk-font-mono);
  color: var(--kk-text-primary);
  text-align: right;
  font-weight: 400;
}
.tb-track {
  height: 5px;
  border-radius: var(--kk-radius-tag);
  background: var(--kk-border);
  overflow: hidden;
}
.tb-fill {
  height: 100%;
  background: var(--kk-brand);
  border-radius: var(--kk-radius-tag);
  transition: width 0.2s ease;
}
@media (prefers-reduced-motion: reduce) {
  .tb-fill { transition: none; }
}
/* 底部入口 */
.board-footer {
  margin-top: 22px;
  padding-top: 16px;
  border-top: 1px solid var(--kk-border);
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}
.foot-item {
  font-size: var(--kk-font-size-dense-md);
  color: var(--kk-text-secondary);
  border: 1px solid var(--kk-border);
  border-radius: var(--kk-radius-card-sm);
  padding: 9px 14px;
  background: transparent;
  cursor: pointer;
  font-family: inherit;
}
.foot-item:hover {
  color: var(--kk-text-primary);
  border-color: var(--kk-border);
}
.foot-item.accent {
  color: var(--kk-brand);
  border-color: var(--kk-a-brand-340);
}
.empty-hint {
  margin-top: 16px;
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-tertiary);
}
</style>
