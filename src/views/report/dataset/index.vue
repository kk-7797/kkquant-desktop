<template>
  <div class="dataset-page">
    <TitleArea title="报表数据集" subtitle="数据集定义（SQL / 静态 JSON），支持字段解析与试运行" />

    <el-card shadow="never">
      <template #header>
        <div class="card-head">
          <span>数据集列表</span>
          <el-button size="small" type="primary" :icon="Plus" @click="openAdd">新增数据集</el-button>
        </div>
      </template>

      <div class="filters">
        <el-input v-model="query.name" placeholder="数据集名称" clearable style="width: 180px" @keyup.enter="load" />
        <el-button type="primary" :icon="Search" @click="load">查询</el-button>
        <el-button :icon="Refresh" @click="() => { query.name = ''; load() }">重置</el-button>
      </div>

      <StateBlock v-if="loadError" type="error" :title="`数据集加载失败：${loadError}`">
        <el-button type="primary" @click="load">重试</el-button>
      </StateBlock>
      <template v-else>
      <DataTable :data="list" :loading="loading" stripe @refresh="load">
        <el-table-column prop="datasetId" label="ID" width="80" />
        <el-table-column prop="code" label="编码" width="160" />
        <el-table-column prop="name" label="名称" min-width="160" show-overflow-tooltip />
        <el-table-column prop="type" label="类型" width="120">
          <template #default="{ row }">
            <el-tag size="small" :type="row.type === 'SQL' ? 'primary' : 'warning'">{{ row.type || 'SQL' }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="datasourceId" label="数据源ID" width="100" />
        <el-table-column prop="status" label="状态" width="90">
          <template #default="{ row }">
            <el-tag :type="row.status === '1' ? 'info' : 'success'" size="small">{{ row.status === '1' ? '停用' : '正常' }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="createTime" label="创建时间" width="170" />
        <el-table-column label="操作" width="240" align="center" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" size="small" @click="openEdit(row)">编辑</el-button>
            <el-button link type="success" size="small" @click="trial(row)">试运行</el-button>
            <el-popconfirm title="确认删除该数据集？" @confirm="remove(row)">
              <template #reference><el-button link type="danger" size="small">删除</el-button></template>
            </el-popconfirm>
          </template>
        </el-table-column>
      </DataTable>
      <pagination-bar v-model:current-page="query.pageNum" v-model:page-size="query.pageSize" :total="total" @change="load" />
      </template>
    </el-card>

    <el-dialog v-model="dialogVisible" :title="editing ? '编辑数据集' : '新增数据集'" width="600px">
      <el-form :model="form" label-width="90px">
        <el-form-item label="编码">
          <el-input v-model="form.code" placeholder="如 DS_SALES" />
        </el-form-item>
        <el-form-item label="名称" required>
          <el-input v-model="form.name" />
        </el-form-item>
        <el-form-item label="类型">
          <el-select v-model="form.type" style="width: 100%">
            <el-option label="SQL 查询" value="SQL" />
            <el-option label="JSON 静态" value="JSON" />
          </el-select>
        </el-form-item>
        <el-form-item label="数据源ID" v-if="form.type === 'SQL'">
          <el-input-number v-model="form.datasourceId" :min="0" />
        </el-form-item>
        <el-form-item label="SQL 语句" v-if="form.type === 'SQL'">
          <el-input v-model="form.sqlContent" type="textarea" :rows="3" placeholder="支持 ${param} 占位符" />
        </el-form-item>
        <el-form-item label="静态JSON" v-else>
          <el-input v-model="form.jsonContent" type="textarea" :rows="3" placeholder="静态数据 JSON" />
        </el-form-item>
        <el-form-item label="状态">
          <el-select v-model="form.status" style="width: 100%">
            <el-option label="正常" value="0" />
            <el-option label="停用" value="1" />
          </el-select>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="save">保存</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="trialVisible" title="试运行结果（前 100 行）" width="680px">
      <pre class="result">{{ trialResult || '无数据' }}</pre>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, onMounted } from 'vue'
import { Plus, Search, Refresh } from '@element-plus/icons-vue'
import ElMessage from 'element-plus/es/components/message/index'
import { listDatasets, addDataset, editDataset, deleteDataset, trialDataset } from '@/api/modules/report'
import TitleArea from '@/components/business/TitleArea.vue'
import DataTable from '@/components/business/DataTable.vue'
import PaginationBar from '@/components/business/PaginationBar.vue'
import StateBlock from '@/components/common/StateBlock.vue'

defineOptions({ name: 'ReportDataset' })

function errText(e: any, fallback: string): string {
  return e?.response?.data?.msg || e?.message || fallback
}

const loading = ref(false)
const loadError = ref('')
const list = ref<any[]>([])
const total = ref(0)
const query = reactive({ pageNum: 1, pageSize: 15, name: '' })

const dialogVisible = ref(false)
const editing = ref(false)
const saving = ref(false)
const form = reactive<any>({ datasetId: undefined, code: '', name: '', type: 'SQL', datasourceId: undefined, sqlContent: '', jsonContent: '', status: '0' })

const trialVisible = ref(false)
const trialResult = ref('')

async function load() {
  loading.value = true
  loadError.value = ''
  try {
    const res = await listDatasets({ pageNum: query.pageNum, pageSize: query.pageSize, name: query.name || undefined })
    const data = (res as any)?.data?.data
    list.value = data?.records || []
    total.value = data?.total ?? list.value.length
  } catch (e) {
    list.value = []
    total.value = 0
    loadError.value = errText(e, '数据集加载失败')
  } finally { loading.value = false }
}
function openAdd() {
  editing.value = false
  Object.assign(form, { datasetId: undefined, code: '', name: '', type: 'SQL', datasourceId: undefined, sqlContent: '', jsonContent: '', status: '0' })
  dialogVisible.value = true
}
function openEdit(row: any) {
  editing.value = true
  Object.assign(form, { ...row })
  dialogVisible.value = true
}
async function save() {
  if (!form.name) { ElMessage.warning('请输入名称'); return }
  saving.value = true
  try {
    if (editing.value) await editDataset(form)
    else await addDataset(form)
    ElMessage.success('已保存')
    dialogVisible.value = false
    await load()
  } catch (e) {
    ElMessage.error(errText(e, '保存失败'))
  } finally { saving.value = false }
}
async function remove(row: any) {
  try {
    await deleteDataset(row.datasetId)
    ElMessage.success('已删除')
    await load()
  } catch (e) { ElMessage.error(errText(e, '删除失败')) }
}
async function trial(row: any) {
  try {
    const res = await trialDataset(row.datasetId)
    trialResult.value = JSON.stringify((res as any)?.data?.data || {}, null, 2)
    trialVisible.value = true
  } catch (e) { ElMessage.error(errText(e, '试运行失败')) }
}
onMounted(load)
</script>

<style scoped>
.dataset-page { padding: 20px; }
.card-head { display: flex; justify-content: space-between; align-items: center; }
.filters { display: flex; gap: 12px; margin-bottom: 16px; flex-wrap: wrap; align-items: center; }
.result { max-height: 420px; overflow: auto; background: var(--el-fill-color-light); padding: 12px; border-radius: var(--kk-radius-xs); font-size: var(--kk-font-size-sm); }
</style>
