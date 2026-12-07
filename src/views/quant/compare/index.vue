<template>
  <div class="compare-page">
    <TitleArea title="回测对比" subtitle="选择 2~10 个回测结果进行归一化对比与排名" />

    <el-card shadow="never">
      <template #header>
        <div class="card-head">
          <span>对比任务</span>
          <el-button size="small" type="primary" @click="openSubmit">提交对比</el-button>
        </div>
      </template>
      <DataTable :data="list" :loading="loading" stripe @refresh="load">
        <el-table-column v-for="col in cols" :key="col" :prop="col" :label="col" min-width="140" show-overflow-tooltip />
        <el-table-column label="操作" width="100" align="center" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" size="small" @click="viewDetail(row)">详情</el-button>
          </template>
        </el-table-column>
      </DataTable>
    </el-card>

    <el-dialog v-model="dialogVisible" title="提交回测对比" width="540px">
      <el-form label-width="100px">
        <el-form-item label="对比任务名"><el-input v-model="form.name" placeholder="如 双均线 vs 海龟" /></el-form-item>
        <el-form-item label="对比类型">
          <el-select v-model="form.compareType" style="width: 100%">
            <el-option label="同策略(SAME_STRATEGY)" value="SAME_STRATEGY" />
            <el-option label="跨策略(CROSS_STRATEGY)" value="CROSS_STRATEGY" />
          </el-select>
        </el-form-item>
        <el-form-item label="回测任务ID">
          <el-input v-model="taskIdsText" type="textarea" :rows="3" placeholder="每行一个 backtest_task ID（2~10 个）" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="submit">提交</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="detailVisible" title="对比结果详情" width="720px">
      <pre class="detail">{{ detailText || '无数据' }}</pre>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted } from 'vue'
import ElMessage from 'element-plus/es/components/message/index'
import { listCompare, submitCompare, getCompare } from '@/api/modules/quant-tools'
import TitleArea from '@/components/business/TitleArea.vue'
import DataTable from '@/components/business/DataTable.vue'

defineOptions({ name: 'QuantCompare' })

const loading = ref(false)
const list = ref<any[]>([])
const cols = ref<string[]>([])
const dialogVisible = ref(false)
const saving = ref(false)
const form = ref({ name: '', compareType: 'SAME_STRATEGY' })
const taskIdsText = ref('')

const detailVisible = ref(false)
const detailText = ref('')

function colKeys(rows: any[]) { return rows.length ? Object.keys(rows[0]) : [] }
async function load() { loading.value = true; try { const r = await listCompare(); list.value = (r as any)?.data?.data || []; cols.value = colKeys(list.value) } finally { loading.value = false } }
function openSubmit() { dialogVisible.value = true }
async function submit() {
  const taskIds = taskIdsText.value.split(/[\s,]+/).map(s => Number(s.trim())).filter(n => !Number.isNaN(n))
  if (taskIds.length < 2) { ElMessage.warning('请至少输入 2 个回测任务 ID'); return }
  saving.value = true
  try { await submitCompare({ taskIds, compareType: form.value.compareType, name: form.value.name }); ElMessage.success('已提交'); dialogVisible.value = false; await load() } finally { saving.value = false }
}
async function viewDetail(row: any) {
  try { const r = await getCompare(row.compareId ?? row.id); detailText.value = JSON.stringify((r as any)?.data?.data || row, null, 2); detailVisible.value = true } catch { detailText.value = JSON.stringify(row, null, 2); detailVisible.value = true }
}
onMounted(load)
</script>

<style scoped>
.compare-page { padding: 20px; }
.card-head { display: flex; justify-content: space-between; align-items: center; }
.detail { max-height: 480px; overflow: auto; background: var(--el-fill-color-light); padding: 12px; border-radius: var(--kk-radius-xs); font-size: var(--kk-font-size-sm); white-space: pre-wrap; }
</style>
