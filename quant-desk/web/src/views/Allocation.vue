<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { api, errText } from '../api'

const summary = ref<any>(null)
const strategies = ref<any[]>([])
const loading = ref(false)
const editing = ref<any>(null)
const editMethod = ref('equal')
const editFixed = ref(0)
const editWeight = ref(1)

const methodLabel: Record<string, string> = {
  equal: '等权', sharpe: '夏普加权', risk_parity: '风险平价', fixed: '固定上限',
}

async function load() {
  loading.value = true
  try {
    const [s, list] = await Promise.all([api.allocationSummary(), api.strategyList()])
    summary.value = s
    strategies.value = list.items
  } catch (e) { ElMessage.error(errText(e)) }
  finally { loading.value = false }
}

function openEdit(strategy: any) {
  editing.value = strategy
  const cfg = summary.value?.strategies?.[strategy.id]
  editMethod.value = cfg?.method || 'equal'
  editFixed.value = cfg?.fixed_capital ?? 0
  editWeight.value = cfg?.weight ?? 1
}

async function saveEdit() {
  if (!editing.value) return
  try {
    await api.allocationSet(editing.value.id, {
      method: editMethod.value,
      fixed_capital: editMethod.value === 'fixed' ? editFixed.value : 0,
      weight: editWeight.value,
    })
    ElMessage.success('已保存')
    editing.value = null
    load()
  } catch (e) { ElMessage.error(errText(e)) }
}

async function resetDaily() {
  try {
    await ElMessageBox.confirm('确认重置今日所有策略的已用资金？', '每日重置', { type: 'warning' })
    await api.allocationResetDaily()
    ElMessage.success('已重置')
    load()
  } catch (e) { if (e !== 'cancel') ElMessage.error(errText(e)) }
}

function fmtMoney(v: number): string {
  return (v ?? 0).toLocaleString('zh-CN', { maximumFractionDigits: 0 })
}

onMounted(load)
</script>

<template>
  <div class="qd-page">
    <div class="qd-card">
      <div class="qd-row">
        <h3 style="margin:0;flex:1">资金分配总览</h3>
        <el-button size="small" @click="load" :loading="loading">刷新</el-button>
        <el-button size="small" type="warning" @click="resetDaily">重置今日已用</el-button>
      </div>
      <div class="qd-grid" style="margin-top:12px">
        <div class="qd-stat">
          <div class="label">总资金</div>
          <div class="value">¥{{ fmtMoney(summary?.total_capital) }}</div>
        </div>
        <div class="qd-stat">
          <div class="label">默认分配方法</div>
          <div class="value">{{ methodLabel[summary?.default_method] || summary?.default_method }}</div>
        </div>
        <div class="qd-stat">
          <div class="label">已配置策略数</div>
          <div class="value">{{ Object.keys(summary?.strategies || {}).length }}</div>
        </div>
      </div>
    </div>

    <div class="qd-card">
      <h3>各策略资金分配</h3>
      <el-table :data="strategies" size="small">
        <el-table-column prop="name" label="策略" width="160" />
        <el-table-column label="状态" width="90">
          <template #default="{ row }">
            <el-tag size="small" :type="row.status === 'live' ? 'success' : 'info'">{{ row.status }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="分配方法" width="110">
          <template #default="{ row }">
            {{ methodLabel[summary?.strategies?.[row.id]?.method] || '未配置' }}
          </template>
        </el-table-column>
        <el-table-column label="固定上限" width="130">
          <template #default="{ row }">
            <span v-if="summary?.strategies?.[row.id]?.method === 'fixed'">
              ¥{{ fmtMoney(summary.strategies[row.id].fixed_capital) }}
            </span>
            <span v-else class="qd-muted">—</span>
          </template>
        </el-table-column>
        <el-table-column label="权重" width="80">
          <template #default="{ row }">
            {{ summary?.strategies?.[row.id]?.weight ?? '—' }}
          </template>
        </el-table-column>
        <el-table-column label="已用资金" width="130">
          <template #default="{ row }">
            ¥{{ fmtMoney(summary?.strategies?.[row.id]?.used_capital || 0) }}
          </template>
        </el-table-column>
        <el-table-column label="可用资金" width="140">
          <template #default="{ row }">
            <span style="color:#10b981;font-weight:600">¥{{ fmtMoney(summary?.strategies?.[row.id]?.available || 0) }}</span>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="90">
          <template #default="{ row }">
            <el-button size="small" @click="openEdit(row)">配置</el-button>
          </template>
        </el-table-column>
      </el-table>
    </div>

    <el-dialog v-model="editing" title="配置资金分配" width="480px">
      <el-form label-width="100px">
        <el-form-item label="策略">{{ editing?.name }}</el-form-item>
        <el-form-item label="分配方法">
          <el-select v-model="editMethod" style="width:100%">
            <el-option label="等权（equal）" value="equal" />
            <el-option label="夏普加权（sharpe）" value="sharpe" />
            <el-option label="风险平价（risk_parity）" value="risk_parity" />
            <el-option label="固定上限（fixed）" value="fixed" />
          </el-select>
        </el-form-item>
        <el-form-item v-if="editMethod === 'fixed'" label="固定资金上限">
          <el-input-number v-model="editFixed" :min="0" :step="10000" style="width:100%" />
        </el-form-item>
        <el-form-item v-else label="权重">
          <el-input-number v-model="editWeight" :min="0" :step="0.5" :precision="1" style="width:100%" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="editing = null">取消</el-button>
        <el-button type="primary" @click="saveEdit">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>
