<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { api, errText } from '../api'

const items = ref<any[]>([])
const detail = ref<any>(null)
const filterStatus = ref('')
const loading = ref(false)
const showCreate = ref(false)
const newName = ref('')
const newCode = ref('')
const newExplanation = ref('')

// AI 生成策略
const showGenerate = ref(false)
const templates = ref<any[]>([])
const genName = ref('')
const genTemplate = ref('')
const genParams = ref<Record<string, any>>({})
const genResult = ref<any>(null)
const genLoading = ref(false)

// 衰减监控
const decay = ref<any>(null)
const decayLoading = ref(false)

const statusColors: Record<string, string> = {
  draft: '#6b7280', verified: '#f59e0b', simulating: '#6366f1',
  live: '#10b981', stopped: '#ef4444',
}
const levelColors: Record<string, string> = {
  green: '#10b981', yellow: '#f59e0b', orange: '#f97316', red: '#ef4444',
}

async function load() {
  loading.value = true
  try {
    const r = await api.strategyList(filterStatus.value ? { status: filterStatus.value } : undefined)
    items.value = r.items
  } catch (e) { ElMessage.error(errText(e)) }
  finally { loading.value = false }
}

async function loadTemplates() {
  try {
    const r = await api.strategyTemplates()
    templates.value = r.templates
    if (r.templates.length) genTemplate.value = r.templates[0].name
  } catch (e) { ElMessage.error(errText(e)) }
}

async function showDetail(id: string) {
  try {
    detail.value = await api.strategyDetail(id)
    decay.value = null
    loadDecay(id)
  } catch (e) { ElMessage.error(errText(e)) }
}

async function loadDecay(id: string) {
  decayLoading.value = true
  try { decay.value = await api.strategyDecay(id) }
  catch (e) { ElMessage.error(errText(e)) }
  finally { decayLoading.value = false }
}

async function evaluateDecay(id: string) {
  try {
    await ElMessageBox.confirm('触发衰减评估？橙/红等级会自动暂停/停用策略。', '衰减评估', { type: 'warning' })
    const r = await api.strategyDecayEvaluate(id)
    ElMessage.warning(r.action_result || `已评估，等级：${r.overall_level}`)
    loadDecay(id)
    load()
    if (detail.value?.strategy?.id === id) showDetail(id)
  } catch (e) { if (e !== 'cancel') ElMessage.error(errText(e)) }
}

async function generate() {
  if (!genName.value) { ElMessage.warning('请输入策略名称'); return }
  if (!genTemplate.value) { ElMessage.warning('请选择模板'); return }
  genLoading.value = true
  genResult.value = null
  try {
    genResult.value = await api.strategyGenerate({
      mode: 'template', name: genName.value,
      template: genTemplate.value, params: genParams.value,
      backtest_code: '600000', backtest_count: 500,
      source: 'web',
    })
    if (genResult.value.ok) ElMessage.success('生成成功')
    else ElMessage.error(genResult.value.error || '生成失败')
    load()
  } catch (e) { ElMessage.error(errText(e)) }
  finally { genLoading.value = false }
}

async function create() {
  try {
    await api.strategyCreate({
      name: newName.value, code: newCode.value,
      explanation: newExplanation.value, source: 'web',
    })
    ElMessage.success('策略创建成功')
    showCreate.value = false
    newName.value = ''; newCode.value = ''; newExplanation.value = ''
    load()
  } catch (e) { ElMessage.error(errText(e)) }
}

async function transition(id: string, status: string) {
  try {
    await ElMessageBox.confirm(`确认将策略转为 ${status}？`, '状态流转', { type: 'warning' })
    await api.strategyTransition(id, status)
    ElMessage.success(`已转为 ${status}`)
    load()
    if (detail.value?.strategy?.id === id) showDetail(id)
  } catch (e) { if (e !== 'cancel') ElMessage.error(errText(e)) }
}

async function del(id: string) {
  try {
    await ElMessageBox.confirm('确认删除策略？', '删除', { type: 'warning' })
    await api.strategyDelete(id)
    ElMessage.success('已删除')
    load()
  } catch (e) { if (e !== 'cancel') ElMessage.error(errText(e)) }
}

async function emergencyStop() {
  try {
    await ElMessageBox.confirm('确认一键全停？所有策略将停止产生新信号。', '紧急处置', { type: 'error' })
    const r = await api.emergencyAllStop()
    ElMessage.warning(`已停止 ${r.stopped}/${r.total} 个策略`)
    load()
  } catch (e) { if (e !== 'cancel') ElMessage.error(errText(e)) }
}

onMounted(() => { load(); loadTemplates() })
</script>

<template>
  <div class="qd-page">
    <div class="qd-card">
      <div class="qd-row">
        <h3 style="margin:0;flex:1">我的策略</h3>
        <el-select v-model="filterStatus" placeholder="状态" clearable style="width:130px" @change="load">
          <el-option label="草稿" value="draft" />
          <el-option label="已验证" value="verified" />
          <el-option label="模拟中" value="simulating" />
          <el-option label="已上线" value="live" />
          <el-option label="已停用" value="stopped" />
        </el-select>
        <el-button size="small" @click="load" :loading="loading">刷新</el-button>
        <el-button size="small" type="primary" @click="showCreate = true">新建策略</el-button>
        <el-button size="small" type="success" @click="showGenerate = true">AI 生成</el-button>
        <el-button size="small" type="danger" @click="emergencyStop">一键全停</el-button>
      </div>
      <el-table :data="items" size="small" style="margin-top:10px" @row-click="(r: any) => showDetail(r.id)">
        <el-table-column prop="name" label="名称" width="150" />
        <el-table-column prop="version" label="版本" width="60" />
        <el-table-column label="状态" width="100">
          <template #default="{ row }">
            <span :style="{ color: statusColors[row.status], fontWeight: 600 }">{{ row.status }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="explanation" label="策略解释" />
        <el-table-column prop="source" label="来源" width="70" />
        <el-table-column label="操作" width="200">
          <template #default="{ row }">
            <el-button v-if="row.status === 'draft'" size="small" type="success" @click.stop="transition(row.id, 'verified')">验证</el-button>
            <el-button v-if="row.status === 'verified'" size="small" @click.stop="transition(row.id, 'simulating')">模拟</el-button>
            <el-button v-if="row.status === 'simulating'" size="small" type="primary" @click.stop="transition(row.id, 'live')">上线</el-button>
            <el-button v-if="row.status !== 'stopped'" size="small" type="danger" @click.stop="transition(row.id, 'stopped')">停用</el-button>
            <el-button size="small" type="danger" @click.stop="del(row.id)">删</el-button>
          </template>
        </el-table-column>
      </el-table>
    </div>

    <el-dialog v-model="showCreate" title="新建策略" width="600px">
      <el-form label-width="80px">
        <el-form-item label="名称">
          <el-input v-model="newName" placeholder="策略名称" />
        </el-form-item>
        <el-form-item label="解释">
          <el-input v-model="newExplanation" placeholder="这条策略在赌什么（必填）" />
        </el-form-item>
        <el-form-item label="代码">
          <el-input v-model="newCode" type="textarea" :rows="8"
                    placeholder="import backtrader as bt&#10;class MyStrategy(bt.Strategy):&#10;    ..." />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="showCreate = false">取消</el-button>
        <el-button type="primary" @click="create">创建</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="showGenerate" title="AI 生成策略（模板填充）" width="640px">
      <el-form label-width="80px">
        <el-form-item label="名称">
          <el-input v-model="genName" placeholder="策略名称" />
        </el-form-item>
        <el-form-item label="模板">
          <el-select v-model="genTemplate" style="width:100%">
            <el-option v-for="t in templates" :key="t.name" :label="`${t.label}（${t.name}）`" :value="t.name" />
          </el-select>
        </el-form-item>
        <el-form-item v-if="genTemplate" label="说明">
          <div class="qd-muted">{{ templates.find(t => t.name === genTemplate)?.description }}</div>
        </el-form-item>
        <el-form-item label="参数">
          <el-input v-model="genParams" type="textarea" :rows="4"
                    placeholder='JSON 参数，如 {"fast": 10, "slow": 30}' />
        </el-form-item>
      </el-form>
      <div v-if="genResult" style="margin-top:8px">
        <el-alert v-if="genResult.ok" type="success" :closable="false"
                  :title="`生成成功，策略 ID：${genResult.strategy?.id}`" />
        <el-alert v-else type="error" :closable="false" :title="genResult.error" />
        <div v-if="genResult.sandbox" style="margin-top:8px">
          <strong>沙箱校验：</strong>
          <el-tag :type="genResult.sandbox.passed ? 'success' : 'danger'" size="small">
            {{ genResult.sandbox.passed ? '通过' : '失败' }}
          </el-tag>
        </div>
        <div v-if="genResult.backtest?.return_pct !== undefined" style="margin-top:8px">
          <strong>自动回测：</strong>
          收益率 {{ (genResult.backtest.return_pct * 100).toFixed(2) }}% ·
          最大回撤 {{ (genResult.backtest.max_drawdown_pct * 100).toFixed(2) }}% ·
          胜率 {{ (genResult.backtest.trades?.win_rate * 100).toFixed(1) }}%
        </div>
      </div>
      <template #footer>
        <el-button @click="showGenerate = false">关闭</el-button>
        <el-button type="primary" :loading="genLoading" @click="generate">生成并回测</el-button>
      </template>
    </el-dialog>

    <div v-if="detail" class="qd-card">
      <h3>策略详情 · {{ detail.strategy.name }}（v{{ detail.strategy.version }}）</h3>
      <el-descriptions :column="2" size="small" border>
        <el-descriptions-item label="状态">
          <span :style="{ color: statusColors[detail.strategy.status], fontWeight: 600 }">{{ detail.strategy.status }}</span>
        </el-descriptions-item>
        <el-descriptions-item label="解释">{{ detail.strategy.explanation }}</el-descriptions-item>
        <el-descriptions-item label="创建时间">{{ detail.strategy.created_at }}</el-descriptions-item>
        <el-descriptions-item label="来源">{{ detail.strategy.source }}</el-descriptions-item>
      </el-descriptions>
      <div style="margin-top:12px">
        <strong>策略代码：</strong>
        <pre class="qd-mono" style="background:#f9fafb;padding:10px;border-radius:6px;margin-top:6px">{{ detail.strategy.code }}</pre>
      </div>
      <div v-if="detail.versions?.length" style="margin-top:12px">
        <strong>版本历史（{{ detail.versions.length }} 个版本）：</strong>
        <el-table :data="detail.versions" size="small" style="margin-top:6px">
          <el-table-column prop="version" label="版本" width="60" />
          <el-table-column prop="created_at" label="时间" />
        </el-table>
      </div>
      <div v-if="detail.backtests?.length" style="margin-top:12px">
        <strong>回测记录（{{ detail.backtests.length }} 次）：</strong>
        <el-table :data="detail.backtests" size="small" style="margin-top:6px">
          <el-table-column prop="market" label="市场" width="80" />
          <el-table-column prop="code" label="标的" width="80" />
          <el-table-column prop="count" label="K线数" width="80" />
          <el-table-column prop="created_at" label="时间" />
        </el-table>
      </div>

      <div style="margin-top:16px;border-top:1px solid #e5e7eb;padding-top:12px">
        <div class="qd-row">
          <strong style="flex:1">衰减监控</strong>
          <el-button size="small" @click="loadDecay(detail.strategy.id)" :loading="decayLoading">刷新</el-button>
          <el-button size="small" type="warning" @click="evaluateDecay(detail.strategy.id)">触发评估</el-button>
        </div>
        <div v-if="decay" style="margin-top:8px">
          <el-descriptions :column="2" size="small" border>
            <el-descriptions-item label="整体等级">
              <span :style="{ color: levelColors[decay.overall_level], fontWeight: 600 }">{{ decay.overall_level }}</span>
            </el-descriptions-item>
            <el-descriptions-item label="处置动作">{{ decay.action || '无' }}</el-descriptions-item>
            <el-descriptions-item label="不可关闭">{{ decay.can_disable ? '否' : '是（强制）' }}</el-descriptions-item>
            <el-descriptions-item label="原因">{{ decay.action_reason || '—' }}</el-descriptions-item>
          </el-descriptions>
          <el-table :data="decay.metrics" size="small" style="margin-top:8px">
            <el-table-column prop="name" label="指标" width="120" />
            <el-table-column prop="value" label="当前值" width="100" />
            <el-table-column prop="threshold" label="阈值" width="100" />
            <el-table-column label="等级" width="80">
              <template #default="{ row }">
                <span :style="{ color: levelColors[row.level], fontWeight: 600 }">{{ row.level }}</span>
              </template>
            </el-table-column>
            <el-table-column prop="detail" label="说明" />
          </el-table>
        </div>
        <div v-else class="qd-muted" style="margin-top:8px">加载中…</div>
      </div>
    </div>
  </div>
</template>