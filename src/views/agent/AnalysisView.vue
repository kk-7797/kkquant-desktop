<script setup lang="ts">
// 个人端「深度分析」：调用 kk-ai Agent Team（多角色辩论），输出可导出的决策报告。
// 与 apps/Agent 的 AnalysisView 同源，接口换成 kk-desktop 的 http 适配层。
import { computed, ref, onMounted, watch } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { listAiTeams, runAiTeamByCode } from '@/api/modules/ai'
import { unwrapApi } from '@/utils/api-response'
import { useMarketStore } from '@/stores/market'

interface TeamItem {
  teamCode: string
  teamName?: string
}
interface MemberResult {
  member?: string
  role?: string
  result?: string
}
interface TeamExecutionResult {
  ok?: boolean
  finalAnswer?: string
  thoughtProcess?: string
  memberResults?: MemberResult[]
  error?: string
}

const market = useMarketStore()
const router = useRouter()
const teamCode = ref('')
const teams = ref<TeamItem[]>([])
const query = ref(market.meta.analysisQuery)
const running = ref(false)
const result = ref<TeamExecutionResult | null>(null)
const teamsError = ref('')

watch(
  () => market.id,
  () => {
    const defaults = market.markets.map((m) => m.analysisQuery)
    if (!query.value.trim() || defaults.includes(query.value)) {
      query.value = market.meta.analysisQuery
    }
  }
)

async function loadTeams() {
  teamsError.value = ''
  try {
    const list = unwrapApi<TeamItem[]>(await listAiTeams()) || []
    teams.value = Array.isArray(list) ? list : []
    const preferred = teams.value.find((t) => /audit|strategy|trade|red|debate/i.test(t.teamCode))
    const enabled = preferred || teams.value.find((t) => t.teamCode)
    if (enabled && !teamCode.value.trim()) teamCode.value = enabled.teamCode
  } catch (e) {
    teamsError.value = (e as Error)?.message || '接口异常'
    ElMessage.warning(`加载团队列表失败：${teamsError.value}`)
  }
}

onMounted(loadTeams)

/**
 * 为什么不能点「运行」。
 * 之前只在点击后弹 ElMessage，用户看到的是"按钮没反应"；改成常驻内联说明 + 禁用按钮，
 * 原因在点之前就可见（也顺带解决了单机模式下团队列表为空时无从下手的问题）。
 */
const runDisabledReason = computed(() => {
  if (!teamCode.value.trim()) {
    return teamsError.value
      ? `团队列表加载失败（${teamsError.value}），请点上方重试，或手动输入团队编码。`
      : teams.value.length
        ? '先选一个 Agent Team 才能运行。'
        : '没有可用的 Agent Team：单机模式未连接策略智能体服务，先到「设置 → AI 模型」配置，或在在线模式下使用。'
  }
  if (!query.value.trim()) return '填写要分析的标的或问题。'
  return ''
})
const canRun = computed(() => !runDisabledReason.value)

async function run() {
  if (!teamCode.value.trim()) {
    ElMessage.warning('请填写 Agent Team Code（后端已注册的团队编码）')
    return
  }
  if (!query.value.trim()) {
    ElMessage.warning('请填写分析标的或问题')
    return
  }
  running.value = true
  result.value = null
  try {
    const r = unwrapApi<TeamExecutionResult>(
      await runAiTeamByCode(teamCode.value.trim(), query.value.trim())
    )
    result.value = r || null
    if (r?.ok === false && r?.error) ElMessage.warning(`分析返回异常：${r.error}`)
    else ElMessage.success('多角色辩论分析完成')
  } catch (e) {
    ElMessage.error(`调用 Agent Team 失败：${(e as Error)?.message || '接口异常'}`)
  } finally {
    running.value = false
  }
}

function exportReport() {
  if (!result.value) return
  const r = result.value
  const members = (r.memberResults || [])
    .map(
      (m) =>
        `<li><b>${m.member || m.role || '成员'}</b>：${(m.result || '').toString().replace(/</g, '&lt;')}</li>`
    )
    .join('')
  const html = `<!doctype html><html lang="zh"><head><meta charset="utf-8"><title>量化决策分析报告</title>
<style>body{font-family:system-ui,'Microsoft YaHei',sans-serif;max-width:900px;margin:40px auto;padding:0 20px;color:#1f2329;line-height:1.6}
h1{border-bottom:2px solid #2f6fed;padding-bottom:8px}.card{background:#f7f9fc;border:1px solid #e3e8f0;border-radius: var(--kk-radius-card-sm);padding:16px;margin:14px 0}
.k{color:#8a94a6;font-size:12px}.up{color:#e23c3c}.down{color:#16a34a}pre{white-space:pre-wrap;background:#0f172a;color:#e2e8f0;padding:14px;border-radius: var(--kk-radius-sm);overflow:auto}
ul{margin:6px 0;padding-left:20px}</style></head><body>
<h1>量化决策分析报告</h1>
<div class="card"><div class="k">分析请求</div><div>${query.value.replace(/</g, '&lt;')}</div></div>
<div class="card"><div class="k">最终结论（多角色辩论裁决）</div><pre>${(r.finalAnswer || r.thoughtProcess || '—')
    .toString()
    .replace(/</g, '&lt;')}</pre></div>
<div class="card"><div class="k">多角色论证</div><ul>${members || '<li>无</li>'}</ul></div>
<div class="card"><div class="k">思考过程</div><pre>${(r.thoughtProcess || '—').toString().replace(/</g, '&lt;')}</pre></div>
<p class="k">本报告由 AI 量化 Agent（多角色辩论式交易智能体）生成，仅供参考，不构成投资建议。</p>
</body></html>`
  const blob = new Blob([html], { type: 'text/html;charset=utf-8' })
  const a = document.createElement('a')
  a.href = URL.createObjectURL(blob)
  a.download = `quant-analysis-${Date.now()}.html`
  a.click()
  URL.revokeObjectURL(a.href)
}
</script>

<template>
  <div class="an-page">
    <div class="an-head">
      <h2>深度分析</h2>
      <p class="sub">
        多角色辩论式决策分析：调用 kk-ai Agent Team（技术 / 基本面 / 情绪分析师 + 多空研究员 + 风险三方辩论）生成深度买卖决策。
      </p>
    </div>

    <el-form class="an-form" label-width="112px">
      <el-form-item label="Agent Team">
        <el-select
          v-model="teamCode"
          filterable
          allow-create
          default-first-option
          placeholder="选择或输入团队编码"
          style="width: 360px"
        >
          <el-option
            v-for="t in teams"
            :key="t.teamCode"
            :label="`${t.teamName || t.teamCode}（${t.teamCode}）`"
            :value="t.teamCode"
          />
        </el-select>
      </el-form-item>
      <el-form-item label="分析标的 / 问题">
        <el-input v-model="query" type="textarea" :rows="3" />
      </el-form-item>
      <el-form-item>
        <el-button
          type="primary"
          :loading="running"
          :disabled="!canRun"
          :title="runDisabledReason || undefined"
          @click="run"
        >运行多角色辩论</el-button>
        <el-button v-if="result" @click="exportReport">导出 HTML 报告</el-button>
      </el-form-item>
      <div v-if="teamsError" class="an-teams-error">
        <span>加载团队列表失败：{{ teamsError }}</span>
        <el-button link type="primary" size="small" @click="loadTeams">重试</el-button>
      </div>
      <p v-if="runDisabledReason" class="an-tip">
        {{ runDisabledReason }}
        <!-- 单机模式没有 Agent Team 时，光说明"去设置"等于让用户自己找；这里直接给两个出口 -->
        <span v-if="!teams.length && !teamsError" class="an-tip-actions">
          <el-button link type="primary" size="small" @click="router.push('/agent/settings').catch(() => {})">
            去设置 · AI 模型
          </el-button>
          <el-button link size="small" @click="router.push('/login').catch(() => {})">
            切换在线模式
          </el-button>
        </span>
      </p>
    </el-form>

    <div v-if="result" class="an-result">
      <el-alert v-if="result.error" :title="`分析异常：${result.error}`" type="error" show-icon />
      <div class="card">
        <div class="k">最终结论</div>
        <pre>{{ result.finalAnswer || result.thoughtProcess || '—' }}</pre>
      </div>
      <div v-if="result.memberResults?.length" class="card">
        <div class="k">多角色论证</div>
        <el-collapse>
          <el-collapse-item
            v-for="(m, i) in result.memberResults"
            :key="i"
            :title="m.member || m.role || `成员 ${i + 1}`"
          >
            <pre>{{ m.result || '—' }}</pre>
          </el-collapse-item>
        </el-collapse>
      </div>
      <div v-if="result.thoughtProcess" class="card">
        <div class="k">思考过程</div>
        <pre>{{ result.thoughtProcess }}</pre>
      </div>
    </div>
  </div>
</template>

<style scoped lang="scss">
.an-page {
  max-width: 1000px;
  padding: 18px;
}

.an-head h2 {
  margin: 0;
  font-size: var(--kk-font-size-xl);
  color: var(--kk-text-primary);
}

.an-teams-error {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 10px;
  padding: 8px 10px;
  border: 1px solid var(--kk-color-danger);
  border-radius: var(--kk-radius-sm);
  color: var(--kk-color-danger);
  font-size: var(--kk-font-size-sm);
}

.sub {
  margin: 4px 0 16px;
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-muted);
}

.an-form {
  margin-bottom: 16px;
  padding: 16px;
  background: var(--kk-bg-card);
  border: 1px solid var(--kk-border-card);
  border-radius: var(--kk-radius-md);
}

.an-tip {
  margin: 0;
  padding-left: 112px;
  font-size: var(--kk-font-size-sm);
  line-height: 1.5;
  color: var(--el-color-warning);
}

.an-tip-actions {
  display: inline-flex;
  gap: 4px;
  margin-left: 8px;
}

.an-result .card {
  margin-bottom: 14px;
  padding: 14px;
  background: var(--kk-bg-card);
  border: 1px solid var(--kk-border-card);
  border-radius: var(--kk-radius-md);
}

.k {
  margin-bottom: 6px;
  font-size: var(--kk-font-size-xs);
  color: var(--kk-text-muted);
}

pre {
  max-height: 420px;
  margin: 0;
  overflow: auto;
  font-size: var(--kk-font-size-sm);
  line-height: 1.6;
  white-space: pre-wrap;
}
</style>
