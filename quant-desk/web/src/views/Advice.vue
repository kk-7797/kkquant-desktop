<script setup lang="ts">
import { ref, computed, onMounted } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { api, errText } from '../api'

interface AdviceItem {
  id: string; created_at: string; trade_date: string; symbol: string
  market: string; side: string; qty: number; price_ref: number | null
  stop_loss: number | null; position_pct: number | null; thesis: string
  confidence: string; evidence: Record<string, any>; status: string
  decided_at: string | null; order_client_id: string | null; source: string
}

const items = ref<AdviceItem[]>([])
const stats = ref<any>(null)
const detail = ref<any>(null)
const filterStatus = ref('')
const filterSymbol = ref('')
const loading = ref(false)

// 策略信号
const signals = ref<any[]>([])
const sigLoading = ref(false)
const sigConflict = ref('')

const statusColors: Record<string, string> = {
  proposed: '#6366f1', accepted: '#10b981', rejected: '#ef4444',
  executed: '#0ea5e9', expired: '#9ca3af',
}
const conflictColors: Record<string, string> = {
  pending: '#6b7280', converted: '#10b981', conflict: '#ef4444',
  merged: '#f59e0b', rejected: '#9ca3af',
}

async function load() {
  loading.value = true
  try {
    const params: any = {}
    if (filterStatus.value) params.status = filterStatus.value
    if (filterSymbol.value) params.symbol = filterSymbol.value
    const [list, s] = await Promise.all([api.adviceList(params), api.adviceStats('week')])
    items.value = list.items
    stats.value = s
  } catch (e) {
    ElMessage.error(errText(e))
  } finally {
    loading.value = false
  }
}

async function loadSignals() {
  sigLoading.value = true
  try {
    const params: any = {}
    if (sigConflict.value) params.conflict_status = sigConflict.value
    const r = await api.signalsList(Object.keys(params).length ? params : undefined)
    signals.value = r.items
  } catch (e) { ElMessage.error(errText(e)) }
  finally { sigLoading.value = false }
}

async function resolveSignal(id: string, accept: boolean) {
  const label = accept ? '接受' : '拒绝'
  try {
    await ElMessageBox.confirm(`确认${label}该冲突信号？`, '信号裁决', { type: 'warning' })
    await api.signalResolve(id, accept)
    ElMessage.success(`已${label}`)
    loadSignals()
    load()
  } catch (e) { if (e !== 'cancel') ElMessage.error(errText(e)) }
}

async function showDetail(id: string) {
  try {
    detail.value = await api.adviceDetail(id)
  } catch (e) {
    ElMessage.error(errText(e))
  }
}

async function decide(id: string, decision: 'accept' | 'reject') {
  const label = decision === 'accept' ? '采纳' : '拒绝'
  try {
    await ElMessageBox.confirm(`确认${label}建议 ${id}？`, `${label}建议`, { type: 'warning' })
  } catch { return }
  try {
    await api.adviceDecide(id, decision)
    ElMessage.success(`已${label}`)
    load()
    if (detail.value?.advice?.id === id) showDetail(id)
  } catch (e) {
    ElMessage.error(errText(e))
  }
}

async function expireOld() {
  try {
    const r = await api.adviceExpire()
    ElMessage.success(`已过期 ${r.expired} 条`)
    load()
  } catch (e) {
    ElMessage.error(errText(e))
  }
}

const evidenceEntries = computed(() => {
  const ev = detail.value?.advice?.evidence
  if (!ev || typeof ev !== 'object') return []
  return Object.entries(ev)
})

onMounted(() => { load(); loadSignals() })
</script>

<template>
  <div class="qd-page">
    <div v-if="stats" class="qd-grid">
      <div class="qd-stat">
        <div class="label">本周建议</div>
        <div class="value">{{ stats.total }}</div>
        <div class="qd-muted">采纳 {{ stats.accepted }} · 拒绝 {{ stats.rejected }}</div>
      </div>
      <div class="qd-stat">
        <div class="label">采纳率</div>
        <div class="value">{{ stats.accept_rate }}%</div>
      </div>
      <div class="qd-stat">
        <div class="label">T+5 胜率</div>
        <div class="value">{{ stats.win_rate }}%</div>
        <div class="qd-muted">已结算 {{ stats.settled }} 条</div>
      </div>
      <div class="qd-stat">
        <div class="label">平均收益</div>
        <div class="value" :style="{ color: stats.avg_pnl_pct >= 0 ? '#ef4444' : '#10b981' }">
          {{ stats.avg_pnl_pct }}%
        </div>
      </div>
    </div>

    <div class="qd-card">
      <div class="qd-row">
        <h3 style="margin:0;flex:1">策略信号 → 建议闭环</h3>
        <el-select v-model="sigConflict" placeholder="冲突状态" clearable style="width:130px" @change="loadSignals">
          <el-option label="待处理 pending" value="pending" />
          <el-option label="已转建议 converted" value="converted" />
          <el-option label="冲突 conflict" value="conflict" />
          <el-option label="已合并 merged" value="merged" />
          <el-option label="已拒绝 rejected" value="rejected" />
        </el-select>
        <el-button size="small" @click="loadSignals" :loading="sigLoading">刷新</el-button>
      </div>
      <div class="qd-muted" style="margin-top:6px">
        策略产生信号后自动冲突检测：同向合并、冲突交用户裁决、无冲突直接转建议。
      </div>
      <el-table :data="signals" size="small" style="margin-top:10px">
        <el-table-column prop="created_at" label="时间" width="150" />
        <el-table-column prop="strategy_id" label="策略" width="120" />
        <el-table-column prop="symbol" label="标的" width="90" />
        <el-table-column prop="side" label="方向" width="60" />
        <el-table-column prop="qty" label="数量" width="70" />
        <el-table-column label="冲突状态" width="100">
          <template #default="{ row }">
            <span :style="{ color: conflictColors[row.conflict_status], fontWeight: 600 }">{{ row.conflict_status }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="advice_id" label="关联建议" width="150">
          <template #default="{ row }">{{ row.advice_id || '—' }}</template>
        </el-table-column>
        <el-table-column label="操作" width="150">
          <template #default="{ row }">
            <template v-if="row.conflict_status === 'conflict'">
              <el-button size="small" type="success" @click="resolveSignal(row.id, true)">接受</el-button>
              <el-button size="small" type="danger" @click="resolveSignal(row.id, false)">拒绝</el-button>
            </template>
            <span v-else class="qd-muted">—</span>
          </template>
        </el-table-column>
      </el-table>
    </div>

    <div class="qd-card">
      <div class="qd-row">
        <h3 style="margin:0;flex:1">建议台账</h3>
        <el-select v-model="filterStatus" placeholder="状态" clearable style="width:130px" @change="load">
          <el-option label="待决策 proposed" value="proposed" />
          <el-option label="已采纳 accepted" value="accepted" />
          <el-option label="已拒绝 rejected" value="rejected" />
          <el-option label="已执行 executed" value="executed" />
          <el-option label="已过期 expired" value="expired" />
        </el-select>
        <el-input v-model="filterSymbol" placeholder="标的" clearable style="width:120px" @change="load" />
        <el-button size="small" @click="load" :loading="loading">刷新</el-button>
        <el-button size="small" @click="expireOld">清理过期</el-button>
      </div>
      <el-table :data="items" size="small" style="margin-top:10px" @row-click="(r: any) => showDetail(r.id)">
        <el-table-column prop="trade_date" label="日期" width="100" />
        <el-table-column label="标的" width="100">
          <template #default="{ row }">{{ row.market }}{{ row.symbol }}</template>
        </el-table-column>
        <el-table-column prop="side" label="方向" width="60" />
        <el-table-column prop="qty" label="数量" width="80" />
        <el-table-column prop="price_ref" label="参考价" width="80" />
        <el-table-column prop="stop_loss" label="止损" width="80" />
        <el-table-column prop="confidence" label="置信度" width="80" />
        <el-table-column label="状态" width="100">
          <template #default="{ row }">
            <span :style="{ color: statusColors[row.status], fontWeight: 600 }">{{ row.status }}</span>
          </template>
        </el-table-column>
        <el-table-column prop="source" label="来源" width="70" />
        <el-table-column label="操作" width="160">
          <template #default="{ row }">
            <template v-if="row.status === 'proposed'">
              <el-button size="small" type="success" @click.stop="decide(row.id, 'accept')">采纳</el-button>
              <el-button size="small" type="danger" @click.stop="decide(row.id, 'reject')">拒绝</el-button>
            </template>
          </template>
        </el-table-column>
      </el-table>
    </div>

    <div v-if="detail" class="qd-card">
      <h3>建议详情 · {{ detail.advice.id }}</h3>
      <el-descriptions :column="2" size="small" border>
        <el-descriptions-item label="标的">{{ detail.advice.market }}{{ detail.advice.symbol }}</el-descriptions-item>
        <el-descriptions-item label="方向">{{ detail.advice.side }}</el-descriptions-item>
        <el-descriptions-item label="数量">{{ detail.advice.qty }}</el-descriptions-item>
        <el-descriptions-item label="参考价">{{ detail.advice.price_ref }}</el-descriptions-item>
        <el-descriptions-item label="止损位">{{ detail.advice.stop_loss }}</el-descriptions-item>
        <el-descriptions-item label="仓位占比">{{ detail.advice.position_pct }}%</el-descriptions-item>
        <el-descriptions-item label="置信度">{{ detail.advice.confidence }}</el-descriptions-item>
        <el-descriptions-item label="状态">
          <span :style="{ color: statusColors[detail.advice.status], fontWeight: 600 }">{{ detail.advice.status }}</span>
        </el-descriptions-item>
        <el-descriptions-item label="创建时间">{{ detail.advice.created_at }}</el-descriptions-item>
        <el-descriptions-item label="决策时间">{{ detail.advice.decided_at || '—' }}</el-descriptions-item>
        <el-descriptions-item label="委托 id">{{ detail.advice.order_client_id || '—' }}</el-descriptions-item>
        <el-descriptions-item label="来源">{{ detail.advice.source }}</el-descriptions-item>
      </el-descriptions>

      <div v-if="detail.advice.thesis" style="margin-top:12px">
        <strong>建议理由：</strong>{{ detail.advice.thesis }}
      </div>

      <div v-if="evidenceEntries.length" style="margin-top:12px">
        <strong>证据链（解释下钻）：</strong>
        <el-table :data="evidenceEntries" size="small" style="margin-top:8px">
          <el-table-column label="字段" width="180">
            <template #default="{ row }">{{ row[0] }}</template>
          </el-table-column>
          <el-table-column label="值">
            <template #default="{ row }">
              <pre class="qd-mono" style="margin:0">{{ JSON.stringify(row[1], null, 2) }}</pre>
            </template>
          </el-table-column>
        </el-table>
      </div>

      <div v-if="detail.outcome" style="margin-top:12px">
        <strong>结算结果（T+{{ detail.outcome.horizon_days }}）：</strong>
        <el-descriptions :column="3" size="small" border style="margin-top:8px">
          <el-descriptions-item label="结算日">{{ detail.outcome.settle_date }}</el-descriptions-item>
          <el-descriptions-item label="结算价">{{ detail.outcome.price_at_settle }}</el-descriptions-item>
          <el-descriptions-item label="收益">{{ detail.outcome.pnl_pct }}%</el-descriptions-item>
          <el-descriptions-item label="结果">
            <span :style="{ color: detail.outcome.outcome === 'win' ? '#ef4444' : detail.outcome.outcome === 'loss' ? '#10b981' : '#9ca3af' }">
              {{ detail.outcome.outcome }}
            </span>
          </el-descriptions-item>
          <el-descriptions-item label="触及止损">{{ detail.outcome.hit_stop ? '是' : '否' }}</el-descriptions-item>
        </el-descriptions>
      </div>
    </div>
  </div>
</template>