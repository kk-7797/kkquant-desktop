<template>
  <div class="sql-query-page">
    <TitleArea title="SQL 查询" subtitle="管理可复用的 SQL 查询模板" />

    <el-card shadow="never">
      <template #header>
        <div class="card-head">
          <span>查询模板</span>
          <el-button type="primary" size="small" :icon="Plus" @click="openCreate">新建查询</el-button>
        </div>
      </template>
      <StateBlock v-if="loadError" type="error" :title="`查询模板加载失败：${loadError}`">
        <el-button type="primary" @click="load">重试</el-button>
      </StateBlock>
      <template v-else>
      <DataTable :data="list" :loading="loading" stripe @refresh="load">
        <el-table-column prop="queryId" label="ID" width="90" />
        <el-table-column prop="queryName" label="名称" min-width="180" />
        <el-table-column prop="sqlText" label="SQL" min-width="300" show-overflow-tooltip />
        <el-table-column prop="datasource" label="数据源" width="140" />
        <el-table-column label="状态" width="100" align="center">
          <template #default="{ row }">
            <el-tag :type="row.enabled === 1 ? 'success' : 'info'" size="small">
              {{ row.enabled === 1 ? '启用' : '停用' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="160" align="center" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" size="small" @click="openEdit(row)">编辑</el-button>
            <el-button
              link
              :type="row.enabled === 1 ? 'warning' : 'success'"
              size="small"
              @click="toggle(row)"
            >{{ row.enabled === 1 ? '停用' : '启用' }}</el-button>
            <el-popconfirm title="确认删除？" @confirm="remove(row)">
              <template #reference>
                <el-button link type="danger" size="small">删除</el-button>
              </template>
            </el-popconfirm>
          </template>
        </el-table-column>
      </DataTable>
      <pagination-bar v-model:current-page="query.pageNum" v-model:page-size="query.pageSize" :total="total" @change="load" />
      </template>
    </el-card>

    <el-dialog v-model="dialogVisible" :title="editing ? '编辑查询' : '新建查询'" width="640px" append-to-body>
      <el-form ref="formRef" :model="form" :rules="rules" label-width="90px">
        <el-form-item label="名称" prop="queryName">
          <el-input v-model="form.queryName" placeholder="如: 查询持仓汇总" />
        </el-form-item>
        <el-form-item label="数据源" prop="datasource">
          <el-input v-model="form.datasource" placeholder="如: market" />
        </el-form-item>
        <el-form-item label="SQL" prop="sqlText">
          <el-input v-model="form.sqlText" type="textarea" :rows="6" placeholder="SELECT ..." />
        </el-form-item>
        <el-form-item label="状态">
          <el-radio-group v-model="form.enabled">
            <el-radio :value="1">启用</el-radio>
            <el-radio :value="0">停用</el-radio>
          </el-radio-group>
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
import {
  getSqlQueryPage,
  addSqlQuery,
  updateSqlQuery,
  deleteSqlQuery,
  toggleSqlQueryEnabled,
  type SysSqlQuery,
  type SqlQueryQuery
} from '@/api/modules/scheduler'
import TitleArea from '@/components/business/TitleArea.vue'
import DataTable from '@/components/business/DataTable.vue'
import PaginationBar from '@/components/business/PaginationBar.vue'
import StateBlock from '@/components/common/StateBlock.vue'

defineOptions({ name: 'SchedulerSqlQuery' })

function errText(e: any, fallback: string): string {
  return e?.response?.data?.msg || e?.message || fallback
}

const loading = ref(false)
const loadError = ref('')
const list = ref<SysSqlQuery[]>([])
const total = ref(0)
const query = reactive<SqlQueryQuery>({ pageNum: 1, pageSize: 15 })

const dialogVisible = ref(false)
const editing = ref(false)
const saving = ref(false)
const formRef = ref<FormInstance>()
const form = reactive<Partial<SysSqlQuery>>({ queryName: '', datasource: '', sqlText: '', enabled: 1 })
const rules: FormRules = {
  queryName: [{ required: true, message: '请输入名称', trigger: 'blur' }],
  sqlText: [{ required: true, message: '请输入 SQL', trigger: 'blur' }]
}

async function load() {
  loading.value = true
  loadError.value = ''
  try {
    const res = await getSqlQueryPage({ pageNum: query.pageNum, pageSize: query.pageSize })
    const data = (res as any)?.data?.data
    list.value = data?.records || data?.list || []
    total.value = data?.total ?? list.value.length
  } catch (e) {
    list.value = []
    total.value = 0
    loadError.value = errText(e, '查询模板加载失败')
  } finally { loading.value = false }
}

function openCreate() {
  editing.value = false
  Object.assign(form, { queryId: undefined, queryName: '', datasource: '', sqlText: '', enabled: 1 })
  dialogVisible.value = true
}
function openEdit(row: any) {
  editing.value = true
  Object.assign(form, { ...row })
  dialogVisible.value = true
}
async function handleSave() {
  if (!formRef.value) return
  await formRef.value.validate(async (valid) => {
    if (!valid) return
    saving.value = true
    try {
      if (editing.value && form.queryId != null) await updateSqlQuery(form as SysSqlQuery)
      else await addSqlQuery(form as SysSqlQuery)
      ElMessage.success('保存成功')
      dialogVisible.value = false
      await load()
    } catch {
      ElMessage.error('保存失败')
    } finally { saving.value = false }
  })
}
async function toggle(row: any) {
  if (row.queryId == null) return
  try {
    await toggleSqlQueryEnabled(row.queryId)
    ElMessage.success('状态已更新')
    await load()
  } catch (e) { ElMessage.error(errText(e, '状态更新失败')) }
}
async function remove(row: any) {
  if (row.queryId == null) return
  try {
    await deleteSqlQuery(row.queryId)
    ElMessage.success('已删除')
    await load()
  } catch (e) { ElMessage.error(errText(e, '删除失败')) }
}

onMounted(load)
</script>

<style scoped>
.sql-query-page { padding: 20px; }
.card-head { display: flex; justify-content: space-between; align-items: center; }
</style>
