<template>
  <div class="grid-engine-panel">
    <el-alert
      type="info"
      :closable="false"
      show-icon
      class="grid-note"
      title="在线网格交易引擎：先保存网格配置，再按前收校验 A 股涨跌停生成单元格，最后写入 GRID_START 命令由 Python Worker 领取。这里不执行回测参数扫描。"
    />

    <el-alert v-if="!strategyId" type="warning" :closable="false" show-icon title="缺少策略 ID，无法操作网格配置" />

    <template v-else>
      <div class="grid-form">
        <el-form inline label-width="80px">
          <el-form-item label="标的" required>
            <el-input v-model="form.symbol" placeholder="如 SH600519" style="width: 140px" aria-label="网格标的" />
          </el-form-item>
          <el-form-item label="市场">
            <el-radio-group v-model="form.market" aria-label="网格市场">
              <el-radio value="A_SHARE">A 股</el-radio>
              <el-radio value="CRYPTO">数字货币</el-radio>
              <el-radio value="US_STOCK">美股</el-radio>
            </el-radio-group>
          </el-form-item>
          <el-form-item label="网格模式">
            <el-radio-group v-model="form.mode" aria-label="网格模式">
              <el-radio value="ARITHMETIC">等差</el-radio>
              <el-radio value="GEOMETRIC">等比</el-radio>
            </el-radio-group>
          </el-form-item>
          <el-form-item label="价格下限" required>
            <el-input-number v-model="form.lowerPrice" :min="0" :precision="4" :step="0.1" style="width: 140px" aria-label="价格下限" />
          </el-form-item>
          <el-form-item label="价格上限" required>
            <el-input-number v-model="form.upperPrice" :min="0" :precision="4" :step="0.1" style="width: 140px" aria-label="价格上限" />
          </el-form-item>
          <el-form-item label="网格数量" required>
            <el-input-number v-model="form.gridCount" :min="1" :max="200" :step="1" style="width: 120px" aria-label="网格数量" />
          </el-form-item>
          <el-form-item label="总资金">
            <el-input-number v-model="form.totalCapital" :min="0" :step="10000" style="width: 150px" aria-label="总资金" />
          </el-form-item>
          <el-form-item v-if="configs.length" label="历史配置">
            <el-select
              v-model="configId"
              placeholder="选择已保存配置"
              style="width: 320px"
              aria-label="历史配置"
              @change="applyConfigById"
            >
              <el-option
                v-for="c in configs"
                :key="c.id"
                :label="`#${c.id} ${c.symbol || ''} ${c.mode || ''} ${c.lowerPrice ?? ''}~${c.upperPrice ?? ''} (${c.gridCount ?? '?'}格)`"
                :value="c.id!"
              />
            </el-select>
          </el-form-item>
          <el-form-item label="前收价">
            <el-input-number v-model="prevClose" :min="0" :precision="4" :step="0.1" style="width: 140px" aria-label="前收价" />
          </el-form-item>
          <el-form-item>
            <el-button type="primary" :loading="saving" @click="saveConfig">保存配置</el-button>
            <el-button :loading="generating" :disabled="!configId" @click="generateCells">生成单元格</el-button>
            <el-button :loading="loadingCells" :disabled="!form.symbol.trim()" @click="loadCells">查询单元格</el-button>
            <el-button
              type="warning"
              :loading="starting"
              :disabled="!configId"
              @click="start"
            >
              启动网格
            </el-button>
          </el-form-item>
        </el-form>
        <p class="grid-hint">
          {{ configId ? `当前配置 #${configId}（${configStatus || 'INIT'}）` : '尚未保存配置' }}
          <span v-if="aShareHint">· A 股生成单元格必须填写前收价用于涨跌停校验</span>
        </p>
      </div>

      <el-alert v-if="error" type="error" :closable="false" show-icon :title="error" class="grid-note" />
      <el-alert v-if="startResult" type="success" :closable="false" show-icon :title="startMessage" class="grid-note" />

      <el-table :data="cells" v-loading="generating || loadingCells" stripe size="small" max-height="320" empty-text="暂无网格单元格">
        <el-table-column prop="cellIndex" label="格号" width="70" align="center" />
        <el-table-column prop="symbol" label="标的" width="110" />
        <el-table-column label="买入价" width="110" align="right">
          <template #default="{ row }">{{ row.buyPrice ?? '—' }}</template>
        </el-table-column>
        <el-table-column label="卖出价" width="110" align="right">
          <template #default="{ row }">{{ row.sellPrice ?? '—' }}</template>
        </el-table-column>
        <el-table-column prop="orderStatus" label="挂单状态" width="100" />
        <el-table-column label="已成交量" width="110" align="right">
          <template #default="{ row }">{{ row.filledQty ?? '—' }}</template>
        </el-table-column>
        <el-table-column label="成交价" width="110" align="right">
          <template #default="{ row }">{{ row.filledPrice ?? '—' }}</template>
        </el-table-column>
      </el-table>
    </template>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  generateGridCells,
  listGridCells,
  listGridConfigs,
  saveGridConfig,
  startGrid,
  type GridCellEntity,
  type GridConfigEntity,
  type GridStartResult,
} from '@/api/modules/quant-grid'
import { unwrapApi } from '@/utils/api-response'

const props = defineProps<{ strategyId?: number }>()

const form = ref({
  symbol: '',
  market: 'A_SHARE',
  mode: 'ARITHMETIC',
  lowerPrice: 1,
  upperPrice: 2,
  gridCount: 10,
  totalCapital: 100000,
})
const prevClose = ref<number | undefined>(undefined)
const configId = ref<number | undefined>(undefined)
const configStatus = ref('')
const configs = ref<GridConfigEntity[]>([])
const cells = ref<GridCellEntity[]>([])
const error = ref('')
const startResult = ref<GridStartResult | null>(null)
const saving = ref(false)
const generating = ref(false)
const loadingCells = ref(false)
const starting = ref(false)

const aShareHint = computed(() => form.value.market === 'A_SHARE')
const startMessage = computed(() => {
  const r = startResult.value
  if (!r) return ''
  return `启动命令已写入（commandId=${r.commandId ?? '—'}，状态=${r.status ?? 'PENDING'}，命令=${r.command ?? 'GRID_START'}）：${r.message || 'Python Worker 将领取执行'}`
})

function errText(e: unknown, fallback: string): string {
  if (e && typeof e === 'object' && 'message' in e && typeof (e as { message: unknown }).message === 'string') {
    return (e as { message: string }).message
  }
  return fallback
}

function validateConfig(): string {
  const f = form.value
  if (!f.symbol.trim()) return '请输入标的代码'
  if (!Number.isFinite(f.lowerPrice) || !Number.isFinite(f.upperPrice)) return '请输入价格上下限'
  if (f.lowerPrice >= f.upperPrice) return '价格下限必须小于上限'
  if (!Number.isInteger(f.gridCount) || f.gridCount <= 0) return '网格数量必须为正整数'
  return ''
}

function applyConfig(cfg: GridConfigEntity) {
  configId.value = cfg.id
  configStatus.value = cfg.status || ''
  form.value = {
    symbol: cfg.symbol || '',
    market: cfg.market || 'A_SHARE',
    mode: cfg.mode || 'ARITHMETIC',
    lowerPrice: cfg.lowerPrice ?? form.value.lowerPrice,
    upperPrice: cfg.upperPrice ?? form.value.upperPrice,
    gridCount: cfg.gridCount ?? form.value.gridCount,
    totalCapital: cfg.totalCapital ?? form.value.totalCapital,
  }
  cells.value = []
  startResult.value = null
}

function applyConfigById(id: number | undefined) {
  const found = configs.value.find((c) => c.id === id)
  if (found) applyConfig(found)
}

async function loadConfigs() {
  if (!props.strategyId) {
    configs.value = []
    return
  }
  try {
    const res = await listGridConfigs(props.strategyId)
    configs.value = unwrapApi<GridConfigEntity[]>(res) || []
    if (!configId.value && configs.value.length) {
      applyConfig(configs.value[0])
    }
  } catch (e: unknown) {
    configs.value = []
    error.value = errText(e, '读取历史网格配置失败')
  }
}

onMounted(loadConfigs)
watch(
  () => props.strategyId,
  () => {
    configId.value = undefined
    configStatus.value = ''
    cells.value = []
    startResult.value = null
    error.value = ''
    loadConfigs()
  },
)

async function saveConfig() {
  if (!props.strategyId) return
  const msg = validateConfig()
  if (msg) {
    error.value = msg
    return
  }
  error.value = ''
  saving.value = true
  try {
    const res = await saveGridConfig(props.strategyId, {
      symbol: form.value.symbol.trim(),
      market: form.value.market,
      mode: form.value.mode,
      lowerPrice: form.value.lowerPrice,
      upperPrice: form.value.upperPrice,
      gridCount: form.value.gridCount,
      totalCapital: form.value.totalCapital,
    })
    const saved = unwrapApi<GridConfigEntity>(res)
    configId.value = saved?.id
    configStatus.value = saved?.status || 'INIT'
    startResult.value = null
    if (!configId.value) {
      error.value = '后端未返回网格配置 ID'
      return
    }
    configs.value = [saved, ...configs.value.filter((c) => c.id !== saved.id)]
    ElMessage.success(`网格配置已保存（#${configId.value}）`)
  } catch (e: unknown) {
    error.value = errText(e, '保存网格配置失败')
    ElMessage.error(error.value)
  } finally {
    saving.value = false
  }
}

async function generateCells() {
  if (!props.strategyId || !configId.value) return
  if (aShareHint.value && (!Number.isFinite(prevClose.value) || (prevClose.value as number) <= 0)) {
    error.value = 'A 股生成单元格必须填写有效前收价'
    return
  }
  error.value = ''
  generating.value = true
  try {
    const res = await generateGridCells(props.strategyId, {
      configId: configId.value,
      prevClose: aShareHint.value ? prevClose.value : undefined,
    })
    cells.value = unwrapApi<GridCellEntity[]>(res) || []
    ElMessage.success(`已生成 ${cells.value.length} 个网格单元格`)
  } catch (e: unknown) {
    error.value = errText(e, '生成网格单元格失败')
    ElMessage.error(error.value)
  } finally {
    generating.value = false
  }
}

async function loadCells() {
  if (!props.strategyId) return
  const symbol = form.value.symbol.trim()
  if (!symbol) {
    error.value = '请输入标的代码'
    return
  }
  error.value = ''
  loadingCells.value = true
  try {
    const res = await listGridCells(props.strategyId, { symbol, page: 1, size: 100 })
    cells.value = unwrapApi<GridCellEntity[]>(res) || []
  } catch (e: unknown) {
    cells.value = []
    error.value = errText(e, '查询网格单元格失败')
    ElMessage.error(error.value)
  } finally {
    loadingCells.value = false
  }
}

async function start() {
  if (!configId.value) return
  try {
    await ElMessageBox.confirm(
      '启动 Grid 会写入 GRID_START 命令并交由 Python Worker 领取执行，确认继续？',
      '启动网格',
      { type: 'warning' },
    )
  } catch {
    return
  }
  error.value = ''
  starting.value = true
  try {
    const res = await startGrid(configId.value)
    startResult.value = unwrapApi<GridStartResult>(res) || {}
    ElMessage.success('启动命令已写入')
  } catch (e: unknown) {
    error.value = errText(e, '启动网格失败')
    ElMessage.error(error.value)
  } finally {
    starting.value = false
  }
}
</script>

<style scoped>
.grid-engine-panel { display: grid; gap: 12px; }
.grid-note { margin: 0; }
.grid-form { border: 1px solid var(--el-border-color-light); border-radius: var(--kk-radius-md); padding: 12px; }
.grid-hint { margin: 0; font-size: var(--kk-font-size-sm); color: var(--kk-text-tertiary); }
</style>