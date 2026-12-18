<template>
  <div class="report-template-page">
    <PageHeader title="研报模板" description="研究报告模板管理与复用；模板骨架、变量占位与预览套用待后端契约。">
      <template #actions>
        <el-button type="primary" size="small" :icon="Plus" @click="openCreate">新建模板</el-button>
      </template>
    </PageHeader>

    <PageCard>
      <DataTable :data="list" :loading="loading" stripe @refresh="load">
        <el-table-column prop="reportId" label="ID" width="90" />
        <el-table-column prop="title" label="模板名称" min-width="220" show-overflow-tooltip />
        <el-table-column prop="authorUserId" label="创建人ID" width="100" />
        <el-table-column prop="relatedTickers" label="适用标的" min-width="160" show-overflow-tooltip />
        <el-table-column label="版本" width="100" align="center">
          <template #default="{ row }">
            <el-tag size="small">v{{ row.currentVersionNo ?? '1' }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="publishedAt" label="更新时间" width="170" />
        <el-table-column label="操作" width="160" align="center" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" size="small" @click="openDetail(row)">查看</el-button>
            <el-popconfirm title="确认删除该模板？" @confirm="remove(row)">
              <template #reference>
                <el-button link type="danger" size="small">删除</el-button>
              </template>
            </el-popconfirm>
          </template>
        </el-table-column>
      </DataTable>
      <PaginationBar v-model:current-page="query.pageNum" v-model:page-size="query.pageSize" :total="total" @change="load" />
    </PageCard>

    <el-dialog v-model="dialogVisible" title="新建研报模板" width="600px" append-to-body>
      <el-form ref="formRef" :model="form" :rules="rules" label-width="90px">
        <el-form-item label="模板名称" prop="title">
          <el-input v-model="form.title" placeholder="如: 周度策略复盘模板" />
        </el-form-item>
        <el-form-item label="关联标的" prop="relatedTickers">
          <el-input v-model="form.relatedTickers" placeholder="如: 600519,000001（逗号分隔）" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="handleSave">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, onMounted } from 'vue'
import { Plus } from '@element-plus/icons-vue'
import ElMessage from 'element-plus/es/components/message/index'
import type { FormInstance, FormRules } from 'element-plus'
import { listReports, createReport, archiveReport, type ResearchReport } from '@/api/modules/quant-report'
import PageHeader from '@/components/business/PageHeader.vue'
import PageCard from '@/components/business/PageCard.vue'
import DataTable from '@/components/business/DataTable.vue'
import PaginationBar from '@/components/business/PaginationBar.vue'
import { unwrapApi } from '@/utils/api-response'

defineOptions({ name: 'QuantReportTemplate' })

interface TemplatePage {
  records?: ResearchReport[]
  list?: ResearchReport[]
  total?: number
}

const loading = ref(false)
const list = ref<ResearchReport[]>([])
const total = ref(0)
const query = reactive({ pageNum: 1, pageSize: 15 })

const dialogVisible = ref(false)
const saving = ref(false)
const formRef = ref<FormInstance>()
const form = reactive<Partial<ResearchReport>>({ title: '', relatedTickers: '' })
const rules: FormRules = {
  title: [{ required: true, message: '请输入模板名称', trigger: 'blur' }]
}

function errTextOf(e: unknown, fallback: string): string {
  if (e instanceof Error && e.message) return e.message
  if (typeof e === 'string' && e) return e
  return fallback
}

async function load() {
  loading.value = true
  try {
    const res = await listReports({ pageNum: query.pageNum, pageSize: query.pageSize })
    const data = unwrapApi<TemplatePage>(res)
    list.value = data?.records || data?.list || []
    total.value = data?.total ?? list.value.length
  } catch (e) {
    list.value = []
    total.value = 0
    ElMessage.error('模板列表加载失败：' + errTextOf(e, '未知错误'))
  } finally {
    loading.value = false
  }
}

function openCreate() {
  form.title = ''
  form.relatedTickers = ''
  dialogVisible.value = true
}

async function handleSave() {
  if (!formRef.value) return
  await formRef.value.validate(async (valid) => {
    if (!valid) return
    saving.value = true
    try {
      await createReport({
        title: form.title!,
        relatedTickers: form.relatedTickers
      })
      ElMessage.success('模板创建成功')
      dialogVisible.value = false
      await load()
    } catch (e) {
      ElMessage.error('创建失败：' + errTextOf(e, '未知错误'))
    } finally {
      saving.value = false
    }
  })
}

function openDetail(row: unknown) {
  const r = row as ResearchReport
  ElMessage.info(`查看模板：${r.title ?? '—'}`)
}

async function remove(row: unknown) {
  const r = row as ResearchReport
  if (r.reportId == null) return
  try {
    await archiveReport(r.reportId)
    ElMessage.success('已删除')
    await load()
  } catch (e) {
    ElMessage.error('删除失败：' + errTextOf(e, '未知错误'))
  }
}

onMounted(load)
</script>

<style scoped>
.report-template-page { padding: 20px; }
</style>
