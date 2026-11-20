<script setup lang="ts">
// 个人端「策略开发」的本地 AI 区：一句话 → 草稿（W5-2）与版本 diff / 逐项回滚（W5-3）。
// 全部走本机 quant-desk，不联网；草稿认不出信号时只显示可说的表达方向，不产出策略。
import { computed, onMounted, ref } from 'vue'
import { ElMessage } from 'element-plus'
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

const EXAMPLES = ['5 日 20 日均线金叉买入', 'RSI 超卖 25 买入', '布林上轨突破', 'MACD 金叉']

const prompt = ref(EXAMPLES[0])
const draft = ref<LocalDraft | null>(null)
const clarify = ref<string[]>([])
const drafting = ref(false)
const saving = ref(false)

const strategies = ref<LocalStrategy[]>([])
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
  try {
    strategies.value = (await listLocalStrategies()).items
  } catch {
    strategies.value = []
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

onMounted(loadStrategies)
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

      <div class="select-row">
        <select v-model="selectedId" class="select" @change="loadVersions">
          <option value="">选择一份策略</option>
          <option v-for="s in strategies" :key="s.id" :value="s.id">
            {{ s.name }}（v{{ s.version }}）
          </option>
        </select>
        <el-button size="small" :loading="loadingVersions" :disabled="!selectedId" @click="loadVersions">刷新版本</el-button>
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
      <div v-if="!strategies.length" class="muted">还没有本地策略；先用上面那句话生成一份草稿。</div>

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
  font-size: 13px;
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
  font-size: 13px;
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
  font-size: 12px;
  color: var(--kk-text-secondary);
  cursor: pointer;
  background: var(--kk-bg-card-hover);
  border: 1px solid var(--kk-border-card);
  border-radius: 10px;

  &:hover {
    border-color: var(--kk-color-primary);
  }
}

.select-row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.select {
  min-width: 160px;
  padding: 5px 8px;
  font-size: 13px;
  color: var(--kk-text-primary);
  background: var(--kk-bg-page);
  border: 1px solid var(--kk-border-card);
  border-radius: var(--kk-radius-sm);
}

.questions {
  margin: 4px 0 0;
  padding-left: 16px;
  font-size: 12px;
}

.muted {
  font-size: 12px;
  color: var(--kk-text-muted);
}
</style>
