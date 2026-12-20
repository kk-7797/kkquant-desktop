<template>
  <div class="compare-page">
    <PageHeader title="回测对比" description="选择 2~10 个回测结果进行归一化对比与排名">
      <template #actions>
        <el-button size="small" type="primary" @click="openSubmit">提交对比</el-button>
      </template>
    </PageHeader>

    <StateBlock v-if="loadError" type="error" :title="`对比列表加载失败：${loadError}`">
      <el-button type="primary" size="small" @click="load">重试</el-button>
    </StateBlock>
    <DataTable v-else :data="list" :loading="loading" stripe @refresh="load">
      <el-table-column prop="compareName" label="名称" min-width="180" show-overflow-tooltip />
      <el-table-column label="类型" width="130" align="center">
        <template #default="{ row }">
          <StatusTag :status="row.compareType" :map="TYPE_MAP" />
        </template>
      </el-table-column>
      <el-table-column prop="taskIds" label="对比任务" min-width="160" show-overflow-tooltip />
      <el-table-column prop="resultSummary" label="摘要" min-width="200" show-overflow-tooltip />
      <el-table-column prop="createBy" label="创建人" width="110" />
      <el-table-column prop="createTime" label="创建时间" width="170" />
      <el-table-column label="操作" width="100" align="center" fixed="right">
        <template #default="{ row }">
          <el-button link type="primary" size="small" @click="viewDetail(row)">详情</el-button>
        </template>
      </el-table-column>
    </DataTable>

    <el-dialog v-model="dialogVisible" title="提交回测对比" width="540px">
      <el-form label-width="100px">
        <el-form-item label="对比任务名"><el-input v-model="form.name" placeholder="如 双均线 vs 海龟" /></el-form-item>
        <el-form-item label="对比类型">
          <el-select v-model="form.compareType" style="width: 100%">
            <el-option label="同策略(SAME_STRATEGY)" value="SAME_STRATEGY" />
            <el-option label="跨策略(CROSS_STRATEGY)" value="CROSS_STRATEGY" />
          </el-select>
        </el-form-item>
        <el-form-item label="回测任务">
          <el-alert v-if="historyError" type="warning" :closable="false" class="history-error">
            {{ historyError }}
            <el-button link type="primary" @click="loadHistory">重试</el-button>
          </el-alert>
          <el-select
            v-model="selectedTaskIds"
            multiple
            filterable
            collapse-tags
            collapse-tags-tooltip
            :placeholder="history.length ? '选择已有回测任务（2~10 个）' : '暂无可用回测任务'"
            style="width: 100%"
          >
            <el-option v-for="t in history" :key="t.taskId ?? t.id" :label="historyLabel(t)" :value="Number(t.taskId ?? t.id)" />
          </el-select>
        </el-form-item>
        <el-form-item label="手动补 ID">
          <el-input v-model="taskIdsText" type="textarea" :rows="2" placeholder="备选：每行一个回测任务 ID，与上方多选合并去重" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="submit">提交</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="detailVisible" title="对比结果详情" width="720px">
      <ResultFields :data="detailData" empty-text="暂无对比结果" />
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted } from 'vue'
import ElMessage from 'element-plus/es/components/message/index'
import { listCompare, submitCompare, getCompare, backtestHistory } from '@/api/modules/quant-tools'
import PageHeader from '@/components/business/PageHeader.vue'
import DataTable from '@/components/business/DataTable.vue'
import StatusTag from '@/components/business/StatusTag.vue'
import ResultFields from '@/components/business/ResultFields.vue'
import StateBlock from '@/components/common/StateBlock.vue'
import type { Tone } from '@/utils/personal-workbench'

defineOptions({ name: 'QuantCompare' })

interface CompareRow {
  compareId?: number
  compareName?: string
  taskIds?: string
  compareType?: string
  resultSummary?: string
  createBy?: string
  createTime?: string
  [key: string]: unknown
}

const TYPE_MAP: Record<string, { text: string; tone: Tone }> = {
  SAME_STRATEGY: { text: '同策略', tone: 'ok' },
  CROSS_STRATEGY: { text: '跨策略', tone: 'warn' },
}

const loading = ref(false)
const loadError = ref('')
const list = ref<CompareRow[]>([])
const dialogVisible = ref(false)
const saving = ref(false)
const form = ref({ name: '', compareType: 'SAME_STRATEGY' })
const selectedTaskIds = ref<number[]>([])
const taskIdsText = ref('')
const history = ref<Array<Record<string, any>>>([])
const historyError = ref('')

const detailVisible = ref(false)
const detailData = ref<Record<string, any> | null>(null)

function errText(e: any, fallback: string) {
  return e?.response?.data?.msg || e?.message || fallback
}

async function load() {
  loading.value = true
  loadError.value = ''
  try {
    const r: any = await listCompare()
    if (r?.data?.code !== undefined && r.data.code !== 200) throw new Error(r.data.msg || '对比列表加载失败')
    list.value = ((r as any)?.data?.data ?? []) as CompareRow[]
  } catch (e) {
    list.value = []
    loadError.value = errText(e, '对比列表加载失败')
  } finally {
    loading.value = false
  }
}

async function loadHistory() {
  historyError.value = ''
  try {
    const r = await backtestHistory()
    history.value = ((r as any)?.data?.data?.records ?? []) as Array<Record<string, any>>
  } catch (e) {
    history.value = []
    historyError.value = '回测任务列表加载失败：' + errText(e, '未知错误')
  }
}

function historyLabel(t: Record<string, any>): string {
  const id = t.taskId ?? t.id
  const strategy = t.strategyId ? ` · 策略 ${t.strategyId}` : ''
  return `#${id}${strategy}`
}

function openSubmit() {
  dialogVisible.value = true
  loadHistory()
}

function mergedTaskIds(): number[] {
  const fromText = taskIdsText.value.split(/[\s,]+/).map((s) => Number(s.trim())).filter((n) => !Number.isNaN(n))
  return Array.from(new Set([...selectedTaskIds.value, ...fromText]))
}

async function submit() {
  const taskIds = mergedTaskIds()
  if (taskIds.length < 2) { ElMessage.warning('请至少选择 2 个回测任务'); return }
  saving.value = true
  try {
    await submitCompare({ taskIds, compareType: form.value.compareType, name: form.value.name })
    ElMessage.success('已提交')
    dialogVisible.value = false
    selectedTaskIds.value = []
    taskIdsText.value = ''
    await load()
  } catch (e) {
    ElMessage.error('提交失败：' + errText(e, '未知错误'))
  } finally {
    saving.value = false
  }
}

async function viewDetail(row: CompareRow) {
  try {
    const r = await getCompare(row.compareId ?? (row.id as number))
    detailData.value = ((r as any)?.data?.data ?? row) as Record<string, any>
  } catch (e) {
    detailData.value = row as Record<string, any>
    ElMessage.warning('对比详情加载失败，已显示列表摘要：' + errText(e, '未知错误'))
  }
  detailVisible.value = true
}

onMounted(load)
</script>

<style scoped>
.compare-page { padding: 20px; }
</style>
