<script setup lang="ts">
// 个人端「策略开发」的本地 AI 区：一句话 → 草稿（W5-2）与版本 diff / 逐项回滚（W5-3）。
// 全部走本机 quant-desk，不联网；草稿认不出信号时只显示可说的表达方向，不产出策略。
import { computed, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { preflightStrategyData } from '@/utils/strategy-data-check'
import {
  checkStrategyData,
  deriveLocalData,
  updateStrategyDataRequirements
} from '@/api/modules/data-capability'
import { useCapabilitySummary } from '@/composables/useCapabilitySummary'
import {
  READY_CAPABILITY_IDS,
  capabilityLabel,
  isCapabilityMissing
} from '@/utils/capability-labels'
import StrategyDraftCard from './StrategyDraftCard.vue'
import StrategyDiffCard from './StrategyDiffCard.vue'
import StrategyExplainCard from './StrategyExplainCard.vue'
import {
  LocalDraftClarifyError,
  diffLocalStrategyVersions,
  draftLocalStrategy,
  explainLocalBacktest,
  listLocalStrategies,
  listLocalStrategyVersions,
  rollbackLocalStrategy,
  rollbackLocalStrategyItems,
  runLocalStrategyBacktest,
  saveLocalStrategyDraft,
  type LocalBacktestExplanation,
  type LocalDraft,
  type LocalStrategy,
  type LocalStrategyVersion,
  type LocalVersionDiff
} from '@/api/modules/local'

const EXAMPLES = ['5 日 20 日均线金叉买入', 'RSI 超卖 25 买入', '布林上轨突破', 'MACD 金叉', 'KDJ 的 J 值小于 5 买入、大于 80 卖出']

const prompt = ref(EXAMPLES[0])
const draft = ref<LocalDraft | null>(null)
const clarify = ref<string[]>([])
const drafting = ref(false)
const saving = ref(false)

const strategies = ref<LocalStrategy[]>([])
const strategiesError = ref('')
const selectedId = ref('')
const versions = ref<LocalStrategyVersion[]>([])
const fromVersion = ref<number | null>(null)
const toVersion = ref<number | null>(null)
const diff = ref<LocalVersionDiff | null>(null)
const loadingVersions = ref(false)
const rollingBack = ref(false)

const explainId = ref('')
const explanation = ref<LocalBacktestExplanation | null>(null)
const runningBacktest = ref(false)
const explaining = ref(false)

const explainTarget = computed(() => strategies.value.find((s) => s.id === explainId.value) || null)

const selected = computed(() => strategies.value.find((s) => s.id === selectedId.value) || null)

/** 契约里的能力 ID 列表（缺省=只依赖 bar.daily，后端已推断好） */
function capsOf(s: LocalStrategy | null | undefined, key: 'required' | 'optional'): string[] {
  const manifest = (s?.data_requirements || {}) as { required?: unknown; optional?: unknown }
  const raw = manifest[key]
  const list = Array.isArray(raw) ? raw.map((c) => String(c)) : []
  // 存量策略没声明契约时，按后端推断的口径只依赖日线；界面按真实口径展示，而不是空着
  if (!list.length && key === 'required') return ['bar.daily']
  return list
}

function manifestNote(s: LocalStrategy | null | undefined): string {
  const manifest = (s?.data_requirements || {}) as {
    inferred?: boolean
    historyBars?: number
    adjust?: string
  }
  if (!manifest || !Object.keys(manifest).length) return '尚未声明'
  const parts: string[] = []
  if (manifest.inferred) parts.push('按存量策略推断')
  if (manifest.historyBars) parts.push(`至少 ${manifest.historyBars} 根日线`)
  if (manifest.adjust && manifest.adjust !== 'none') parts.push(`复权 ${manifest.adjust}`)
  return parts.join(' · ') || '已声明'
}

// ── 数据需求：中文名 + 真实状态 + 可编辑契约（KKQ-IMP-DATA-002 P1/P2） ──────────

const router = useRouter()
const { capabilities: capsList, ensure: ensureCaps, refresh: refreshCaps, statusOf } = useCapabilitySummary()

function openDataCapabilities() {
  void router.push({ path: '/agent/settings', query: { focus: 'data-capability' } })
}

const STATUS_TEXT: Record<string, string> = {
  ok: '可用',
  degraded: '不稳定',
  absent: '未启动',
  auth: '未登录',
  unsupported: '该源不支持',
  timeout: '超时',
  empty: '无数据',
  error: '异常',
  unknown: '未探测',
  planned: '规划中',
  unconfigured: '无来源'
}

function capStatusText(id: string): string {
  const status = statusOf(id)
  return status ? STATUS_TEXT[status] || status : ''
}

function capMissing(id: string): boolean {
  return isCapabilityMissing(statusOf(id))
}

/** 门禁真正会拦的状态：空派生、异常、超时也算缺数据，不能只标 absent */
const GAP_STATUSES = new Set(['empty', 'absent', 'auth', 'unsupported', 'timeout', 'error', 'unconfigured'])

function capGap(id: string): boolean {
  const status = statusOf(id)
  return Boolean(status && GAP_STATUSES.has(status))
}

const DERIVED_FIXABLE = new Set(['limit.pool', 'profile.security'])

const strategyGaps = computed(() => strategies.value
  .map((s) => ({
    id: s.id,
    name: s.name,
    caps: orderedGapCaps(capsOf(s, 'required'))
  }))
  .filter((s) => s.caps.length > 0))

/** 必需能力按固定顺序去重，提示里不重复念同一项 */
function orderedGapCaps(caps: string[]): string[] {
  return Array.from(new Set(caps)).filter(capGap).sort()
}

const gapCaps = computed(() => Array.from(
  new Set(strategyGaps.value.flatMap((s) => s.caps))))

const fixableGapCaps = computed(() => gapCaps.value.filter((c) => DERIVED_FIXABLE.has(c)))

const fixingGap = ref(false)

async function fixStrategyGaps() {
  const caps = [...fixableGapCaps.value] as Array<'limit.pool' | 'profile.security'>
  if (!caps.length) {
    openDataCapabilities()
    return
  }
  const targets = [...strategyGaps.value]
  fixingGap.value = true
  try {
    for (const capability of caps) {
      await deriveLocalData({ capability, count: 250, incremental: true })
    }
    await refreshCaps()
    const stillBlocked: string[] = []
    for (const target of targets) {
      try {
        const check = await checkStrategyData(target.id, 'backtest')
        if (!check.ok || check.blocked) stillBlocked.push(target.name)
      } catch {
        stillBlocked.push(target.name)
      }
    }
    if (!stillBlocked.length) {
      ElMessage.success(`已生成 ${caps.map(capabilityLabel).join('、')}，相关策略数据门禁已通过`)
    } else {
      const names = stillBlocked.slice(0, 3).join('、')
      ElMessage.warning(`已生成缺失派生；仍有 ${stillBlocked.length} 份策略缺数据：${names}${stillBlocked.length > 3 ? ' 等' : ''}，请到设置页看能力矩阵`)
    }
  } catch (e) {
    ElMessage.error(`生成缺失数据失败：${(e as Error)?.message || '接口异常'}`)
  } finally {
    fixingGap.value = false
  }
}

type ReqLevel = 'none' | 'optional' | 'required'

const editingReq = ref(false)
const savingReq = ref(false)
const reqDraft = reactive<Record<string, ReqLevel>>({})
const crossSectionDraft = ref(false)

/** 优先用引擎回来的词表（带中文名），引擎没起来时退回本地静态表，保证编辑器可开 */
const editableCaps = computed<Array<{ id: string; label: string }>>(() => {
  const fromApi = capsList.value.filter((cap) => !cap.planned)
  if (fromApi.length) return fromApi.map((cap) => ({ id: cap.id, label: cap.label }))
  return READY_CAPABILITY_IDS.map((id) => ({ id, label: capabilityLabel(id) }))
})

const RUNTIME_CAPABILITY_IDS = new Set(['bar.daily', 'limit.pool', 'profile.security', 'universe.cn'])

function runtimeSupports(id: string): boolean {
  return RUNTIME_CAPABILITY_IDS.has(id)
}

/** 横截面策略在回测/模拟/实盘都按多标的 data feed 运行 */
function onCrossSectionChange(value: boolean) {
  crossSectionDraft.value = value
  if (value) reqDraft['universe.cn'] = 'required'
  else if (reqDraft['universe.cn'] === 'required') reqDraft['universe.cn'] = 'none'
}

const reqWarn = computed(() => {
  if (!editingReq.value) return ''
  const extra = Object.entries(reqDraft)
    .filter(([id, level]) => level === 'required' && !runtimeSupports(id))
    .map(([id]) => capabilityLabel(id))
  if (!extra.length) return ''
  return `当前运行时只投递日线、涨停池、证券画像和 A 股目录：保存后回测/启动会被拦下（DATA_RUNTIME_UNSUPPORTED），建议把「${extra.join('、')}」改为可选。`
})

function resetReqDraft(s: LocalStrategy) {
  const manifest = (s.data_requirements || {}) as {
    required?: unknown
    optional?: unknown
    crossSection?: unknown
  }
  const required = Array.isArray(manifest.required) ? manifest.required.map(String) : ['bar.daily']
  const optional = Array.isArray(manifest.optional) ? manifest.optional.map(String) : []
  crossSectionDraft.value = Boolean(manifest.crossSection)
  for (const key of Object.keys(reqDraft)) delete reqDraft[key]
  for (const cap of editableCaps.value) {
    reqDraft[cap.id] = required.includes(cap.id)
      ? 'required'
      : optional.includes(cap.id)
        ? 'optional'
        : 'none'
  }
  // 日线是运行时基础能力，不可取消
  reqDraft['bar.daily'] = 'required'
  editingReq.value = true
  void ensureCaps()
}

function toggleReqEditor(s: LocalStrategy) {
  if (editingReq.value) {
    editingReq.value = false
    return
  }
  resetReqDraft(s)
}

async function saveReq(s: LocalStrategy) {
  savingReq.value = true
  try {
    if (crossSectionDraft.value) reqDraft['universe.cn'] = 'required'
    const required = Object.entries(reqDraft)
      .filter(([, level]) => level === 'required')
      .map(([id]) => id)
    const optional = Object.entries(reqDraft)
      .filter(([, level]) => level === 'optional')
      .map(([id]) => id)
    // 保留 historyBars / adjust 等已有字段，只覆盖 required/optional；
    // 横截面时把 universe.symbols 清空 = 回测自动用本机已覆盖的 A 股目录。
    const oldManifest = (s.data_requirements || {}) as Record<string, unknown>
    const universe = crossSectionDraft.value
      ? { kind: 'list', symbols: [], limit: 50 }
      : oldManifest.universe
    const manifest = {
      ...oldManifest,
      required,
      optional,
      crossSection: crossSectionDraft.value,
      ...(universe ? { universe } : {})
    }
    const res = await updateStrategyDataRequirements(s.id, manifest as Record<string, unknown>)
    editingReq.value = false
    await loadStrategies()
    const summary = res.dataCheck?.summary || '已保存'
    if (res.dataCheck?.blocked) ElMessage.warning(`已保存，但门禁会拦下：${summary}`)
    else ElMessage.success(`数据需求已保存：${summary}`)
  } catch (e) {
    ElMessage.error(`保存数据需求失败：${(e as Error)?.message || '接口异常'}`)
  } finally {
    savingReq.value = false
  }
}

async function generateDraft() {
  if (!prompt.value.trim()) return
  drafting.value = true
  clarify.value = []
  try {
    draft.value = await draftLocalStrategy({ prompt: prompt.value.trim() })
  } catch (e) {
    draft.value = null
    if (e instanceof LocalDraftClarifyError) {
      clarify.value = e.questions
    } else {
      ElMessage.error(`生成草稿失败：${(e as Error)?.message || '接口异常'}`)
    }
  } finally {
    drafting.value = false
  }
}

async function saveDraft(payload: { name: string; assumptions: Record<string, string> }) {
  if (!draft.value) return
  saving.value = true
  try {
    const resp = await saveLocalStrategyDraft({
      prompt: prompt.value.trim(),
      name: payload.name,
      code: draft.value.code,
      params: draft.value.params,
      assumptions: payload.assumptions,
      tags: ['local-ai']
    })
    if (!resp.ok) {
      ElMessage.error(resp.error || '沙箱未通过，草稿未保存')
      return
    }
    ElMessage.success(`已保存草稿 v${resp.strategy?.version ?? 1}`)
    await loadStrategies()
    if (resp.strategy?.id) {
      selectedId.value = resp.strategy.id
      explainId.value = resp.strategy.id
      await loadVersions()
    }
  } catch (e) {
    ElMessage.error(`保存失败：${(e as Error)?.message || '接口异常'}`)
  } finally {
    saving.value = false
  }
}

async function loadStrategies() {
  strategiesError.value = ''
  try {
    strategies.value = (await listLocalStrategies()).items
  } catch (e) {
    strategies.value = []
    strategiesError.value = (e as Error)?.message || '接口异常'
  }
}

async function loadVersions() {
  if (!selectedId.value) {
    versions.value = []
    return
  }
  loadingVersions.value = true
  try {
    versions.value = (await listLocalStrategyVersions(selectedId.value)).items
    const latest = versions.value[0]?.version ?? null
    const older = versions.value[1]?.version ?? latest
    fromVersion.value = older
    toVersion.value = latest
    diff.value = null
  } catch (e) {
    versions.value = []
    ElMessage.error(`读取版本失败：${(e as Error)?.message || '接口异常'}`)
  } finally {
    loadingVersions.value = false
  }
}

async function loadDiff() {
  if (!selectedId.value || !fromVersion.value) return
  try {
    diff.value = await diffLocalStrategyVersions(
      selectedId.value, fromVersion.value, toVersion.value ?? undefined)
  } catch (e) {
    diff.value = null
    ElMessage.error(`读取差异失败：${(e as Error)?.message || '接口异常'}`)
  }
}

async function rollbackItems(keys: string[]) {
  if (!selectedId.value || !fromVersion.value) return
  rollingBack.value = true
  try {
    const r = await rollbackLocalStrategyItems(selectedId.value, fromVersion.value, keys)
    ElMessage.success(`已回滚 ${r.applied.length} 项，生成新版本 v${r.strategy?.version ?? '?'}`)
    await loadVersions()
    await loadDiff()
  } catch (e) {
    ElMessage.error(`回滚失败：${(e as Error)?.message || '接口异常'}`)
  } finally {
    rollingBack.value = false
  }
}

async function rollbackAll() {
  if (!selectedId.value || !fromVersion.value) return
  rollingBack.value = true
  try {
    const s = await rollbackLocalStrategy(selectedId.value, fromVersion.value)
    ElMessage.success(`已整版回到 v${fromVersion.value}（新版本 v${s.version}）`)
    await loadVersions()
    await loadDiff()
  } catch (e) {
    ElMessage.error(`整版回滚失败：${(e as Error)?.message || '接口异常'}`)
  } finally {
    rollingBack.value = false
  }
}

async function runBacktest() {
  if (!explainId.value) return
  runningBacktest.value = true
  explanation.value = null
  try {
    // 先体检再打回测：缺必需数据时在这里给出「缺什么、怎么补」，
    // 而不是等回测跑了才报一个技术错误。
    if (
    !(await preflightStrategyData(explainId.value, 'backtest', {
      onViewAllCapabilities: openDataCapabilities
    }))
  ) return
    const r = await runLocalStrategyBacktest(explainId.value)
    if (!r.ok) {
      ElMessage.error(r.error || '回测没跑出结果')
      return
    }
    const sample = r.market_source === 'offline_sample'
    ElMessage.success(
      sample
        ? `回测完成：${r.backtest?.bars ?? 0} 根 K 线（内置样例行情，非真实行情）`
        : `回测完成：${r.backtest?.bars ?? 0} 根 K 线`
    )
  } catch (e) {
    ElMessage.error(`回测失败：${(e as Error)?.message || '接口异常'}`)
  } finally {
    runningBacktest.value = false
  }
}

async function explainBacktest() {
  if (!explainId.value) return
  explaining.value = true
  try {
    explanation.value = await explainLocalBacktest(explainId.value)
  } catch (e) {
    explanation.value = null
    ElMessage.error(`解释失败：${(e as Error)?.message || '先给这份策略跑一次回测'}`)
  } finally {
    explaining.value = false
  }
}

onMounted(() => {
  void loadStrategies()
  void ensureCaps()
})
</script>

<template>
  <div class="local-strategy">
    <div class="pane">
      <div class="pane-head">
        <span class="pane-title">一句话生成策略草稿</span>
        <span class="muted">本机生成，不联网；认不出信号只会反问，不会编一个策略</span>
      </div>
      <div class="prompt-row">
        <input v-model="prompt" class="prompt" placeholder="例如：5 日 20 日均线金叉买入 600000" @keyup.enter="generateDraft" />
        <el-button type="primary" size="small" :loading="drafting" @click="generateDraft">生成草稿</el-button>
      </div>
      <div class="chips">
        <span v-for="ex in EXAMPLES" :key="ex" class="chip" @click="prompt = ex">{{ ex }}</span>
      </div>

      <el-alert
        v-if="clarify.length"
        type="info"
        :closable="false"
        show-icon
        title="没认出想用哪类信号，换个说法再试"
      >
        <ul class="questions">
          <li v-for="q in clarify" :key="q">{{ q }}</li>
        </ul>
      </el-alert>

      <StrategyDraftCard v-if="draft" :draft="draft" @save="saveDraft" />
      <div v-if="draft && saving" class="muted">保存中…</div>
    </div>

    <div class="pane">
      <div class="pane-head">
        <span class="pane-title">版本对照与回滚</span>
        <span class="muted">参数逐项对照；回滚会生成新版本，不覆盖历史</span>
      </div>

      <div v-if="strategyGaps.length" class="strategy-gap">
        <div class="strategy-gap-text">
          <strong>{{ strategyGaps.length }} 份策略缺必需数据</strong>
          <span>{{ gapCaps.map(capabilityLabel).join('、') }}：生成后会自动重跑数据门禁</span>
        </div>
        <el-button
          size="small"
          type="primary"
          plain
          :loading="fixingGap"
          @click="fixStrategyGaps"
        >{{ fixableGapCaps.length ? '生成缺失派生' : '去设置修复' }}</el-button>
      </div>

      <div class="select-row">
        <select v-model="selectedId" class="select" @change="loadVersions">
          <option value="">选择一份策略</option>
          <option v-for="s in strategies" :key="s.id" :value="s.id">
            {{ s.name }}（v{{ s.version }}）
          </option>
        </select>
        <el-button size="small" :loading="loadingVersions" :disabled="!selectedId" @click="loadVersions">刷新版本</el-button>
      </div>

      <div v-if="selected" class="req-row">
        <span class="muted">数据需求</span>
        <el-tag
          v-for="c in capsOf(selected, 'required')"
          :key="`r-${c}`"
          size="small"
          :type="capMissing(c) ? 'danger' : 'primary'"
          :title="capStatusText(c)"
        >{{ capabilityLabel(c) }}</el-tag>
        <el-tag
          v-for="c in capsOf(selected, 'optional')"
          :key="`o-${c}`"
          size="small"
          :type="capMissing(c) ? 'warning' : 'info'"
          :title="capStatusText(c)"
        >可选 {{ capabilityLabel(c) }}</el-tag>
        <span class="muted">{{ manifestNote(selected) }}</span>
        <el-button link type="primary" size="small" class="req-edit-toggle" @click="toggleReqEditor(selected)">
          {{ editingReq ? '取消' : '编辑' }}
        </el-button>
      </div>

      <div v-if="selected && editingReq" class="req-editor">
        <div class="req-editor-hint">
          日线是运行时基础能力，不可取消；涨停池、证券画像、A 股目录可直接投递。勾选横截面后，回测/模拟/实盘都按标的池跑多标的 data feed；其它能力声明为「必需」会被运行时拦下，声明为「可选」只在结果里标记降级。
        </div>
        <div class="req-editor-cross">
          <el-checkbox
            v-model="crossSectionDraft"
            @change="onCrossSectionChange(Boolean($event))"
          >横截面</el-checkbox>
          <span class="muted">回测用本机目录，模拟/实盘用启动时填的标的池（2–50 只）；不填时取成交额前 50 只</span>
        </div>
        <div v-for="cap in editableCaps" :key="cap.id" class="req-editor-row">
          <span class="req-editor-name">
            {{ cap.label }}
            <code class="req-editor-id">{{ cap.id }}</code>
          </span>
          <el-radio-group v-model="reqDraft[cap.id]" size="small" :disabled="cap.id === 'bar.daily'">
            <el-radio-button value="none">不需要</el-radio-button>
            <el-radio-button value="optional">可选</el-radio-button>
            <el-radio-button value="required">必需</el-radio-button>
          </el-radio-group>
          <span v-if="!runtimeSupports(cap.id)" class="req-editor-unsupported">运行时不可投递</span>
          <span class="req-editor-state" :class="{ 'is-missing': capMissing(cap.id) }">
            {{ capStatusText(cap.id) }}
          </span>
        </div>
        <div v-if="reqWarn" class="req-editor-warn">{{ reqWarn }}</div>
        <div class="req-editor-actions">
          <el-button size="small" type="primary" :loading="savingReq" @click="saveReq(selected)">保存</el-button>
          <el-button size="small" :disabled="savingReq" @click="toggleReqEditor(selected)">取消</el-button>
        </div>
      </div>

      <div v-if="versions.length" class="select-row">
        <select v-model.number="fromVersion" class="select">
          <option v-for="v in versions" :key="v.version" :value="v.version">旧：v{{ v.version }}</option>
        </select>
        <span class="muted">→</span>
        <select v-model.number="toVersion" class="select">
          <option v-for="v in versions" :key="v.version" :value="v.version">新：v{{ v.version }}</option>
        </select>
        <el-button size="small" @click="loadDiff">对照</el-button>
      </div>

      <div v-if="selected && !versions.length" class="muted">{{ selected.name }} 还没有版本记录</div>
      <div v-if="strategiesError" class="req-editor-warn">
        本地策略加载失败：{{ strategiesError }}
        <el-button size="small" @click="loadStrategies">重试</el-button>
      </div>
      <div v-else-if="!strategies.length" class="muted">还没有本地策略；先用上面那句话生成一份草稿。</div>

      <StrategyDiffCard v-if="diff" :diff="diff" @rollback="rollbackItems" @rollback-all="rollbackAll" />
      <div v-if="rollingBack" class="muted">回滚中…</div>
    </div>

    <div class="pane">
      <div class="pane-head">
        <span class="pane-title">回测解释</span>
        <span class="muted">解释里的每个数字都要能在报告里找到同值；做不到的项目会写"判不了"</span>
      </div>
      <div class="select-row">
        <select v-model="explainId" class="select">
          <option value="">选择一份策略</option>
          <option v-for="s in strategies" :key="s.id" :value="s.id">{{ s.name }}（v{{ s.version }}）</option>
        </select>
        <el-button size="small" :loading="runningBacktest" :disabled="!explainId" @click="runBacktest">跑一次回测</el-button>
        <el-button size="small" type="primary" :loading="explaining" :disabled="!explainId" @click="explainBacktest">解释回测</el-button>
      </div>
      <div v-if="explainTarget" class="req-row">
        <span class="muted">数据需求</span>
        <el-tag
          v-for="c in capsOf(explainTarget, 'required')"
          :key="`er-${c}`"
          size="small"
          :type="capMissing(c) ? 'danger' : 'primary'"
          :title="capStatusText(c)"
        >{{ capabilityLabel(c) }}</el-tag>
        <el-tag
          v-for="c in capsOf(explainTarget, 'optional')"
          :key="`eo-${c}`"
          size="small"
          :type="capMissing(c) ? 'warning' : 'info'"
          :title="capStatusText(c)"
        >可选 {{ capabilityLabel(c) }}</el-tag>
        <span class="muted">{{ manifestNote(explainTarget) }}</span>
      </div>
      <div v-if="explainTarget && !explanation" class="muted">{{ explainTarget.name }}：先跑回测，再解释</div>
      <StrategyExplainCard v-if="explanation" :explanation="explanation" />
    </div>
  </div>
</template>

<style scoped lang="scss">
.local-strategy {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.pane {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 12px;
  background: var(--kk-bg-card);
  border: 1px solid var(--kk-border-card);
  border-radius: var(--kk-radius-md);
}

.pane-head {
  display: flex;
  align-items: baseline;
  gap: 10px;
}

.pane-title {
  font-size: var(--kk-font-size-body);
  font-weight: 600;
  color: var(--kk-text-primary);
}

.prompt-row {
  display: flex;
  gap: 8px;
}

.prompt {
  flex: 1;
  min-width: 0;
  padding: 6px 10px;
  font-size: var(--kk-font-size-body);
  color: var(--kk-text-primary);
  background: var(--kk-bg-page);
  border: 1px solid var(--kk-border-card);
  border-radius: var(--kk-radius-sm);
  outline: none;

  &:focus {
    border-color: var(--kk-color-primary);
  }
}

.chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.chip {
  padding: 2px 10px;
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-secondary);
  cursor: pointer;
  background: var(--kk-bg-card-hover);
  border: 1px solid var(--kk-border-card);
  border-radius: var(--kk-radius-card-sm);

  &:hover {
    border-color: var(--kk-color-primary);
  }
}

.strategy-gap {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 8px 10px;
  border: 1px solid var(--kk-danger-border);
  border-radius: var(--kk-radius-sm);
  background: var(--kk-danger-surface);
}

.strategy-gap-text {
  display: flex;
  flex-direction: column;
  gap: 2px;
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-secondary);

  strong {
    color: var(--kk-color-danger);
  }
}

.select-row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.req-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  font-size: var(--kk-font-size-sm);
}

.select {
  min-width: 160px;
  padding: 5px 8px;
  font-size: var(--kk-font-size-body);
  color: var(--kk-text-primary);
  background: var(--kk-bg-page);
  border: 1px solid var(--kk-border-card);
  border-radius: var(--kk-radius-sm);
}

.questions {
  margin: 4px 0 0;
  padding-left: 16px;
  font-size: var(--kk-font-size-sm);
}

.muted {
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-muted);
}

/* 数据需求编辑：能力清单按行铺，状态点放右侧，保存前能看到"会被拦"的提示 */
.req-edit-toggle {
  margin-left: auto;
}

.req-editor {
  margin-top: 8px;
  padding: 10px 12px;
  font-size: var(--kk-font-size-sm);
  background: var(--kk-bg-page);
  border: 1px solid var(--kk-border-card);
  border-radius: var(--kk-radius-control);
}

.req-editor-hint {
  margin-bottom: 8px;
  line-height: 1.6;
  color: var(--kk-text-muted);
}

.req-editor-cross {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-bottom: 8px;
  padding: 6px 8px;
  border: 1px dashed var(--kk-border);
  border-radius: var(--kk-radius-control);
}

.req-editor-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  padding: 6px 0;
  border-bottom: 1px dashed var(--kk-border);

  &:last-of-type {
    border-bottom: 0;
  }
}

.req-editor-name {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 120px;
  color: var(--kk-text-secondary);
}

.req-editor-id {
  padding: 0 4px;
  font-size: var(--kk-font-size-xs);
  color: var(--kk-text-muted);
  background: var(--kk-bg-card-hover);
  border-radius: var(--kk-radius-2xs);
}

.req-editor-unsupported {
  padding: 0 5px;
  font-size: var(--kk-font-size-2xs);
  line-height: 18px;
  color: var(--el-color-warning);
  border: 1px solid color-mix(in srgb, var(--el-color-warning) 45%, transparent);
  border-radius: var(--kk-radius-2xs);
}

.req-editor-state {
  margin-left: auto;
  font-size: var(--kk-font-size-xs);
  color: var(--kk-text-muted);

  &.is-missing {
    color: var(--el-color-danger);
  }
}

.req-editor-warn {
  margin-top: 8px;
  padding: 6px 8px;
  line-height: 1.5;
  color: var(--el-color-warning);
  background: var(--el-color-warning-light-9);
  border-radius: var(--kk-radius-xs);
}

.req-editor-actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  margin-top: 10px;
}
</style>
