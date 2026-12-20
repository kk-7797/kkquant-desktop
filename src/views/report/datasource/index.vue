<template>
  <div class="ds-page">
    <TitleArea title="报表数据源（旧）" subtitle="报表数据源管理（旧接口，已废弃，建议改用 /report/ds）" />

    <el-alert type="info" :closable="false" title="该模块为过渡期保留的旧接口，新增/维护请使用「报表数据源」(/report/ds)。" style="margin-bottom: 12px" />

    <el-card shadow="never">
      <template #header>
        <div class="card-head">
          <span>数据源列表</span>
          <el-button size="small" type="primary" :icon="Plus" @click="openAdd">新增数据源</el-button>
        </div>
      </template>

      <div class="filters">
        <el-input v-model="query.name" placeholder="数据源名称" clearable style="width: 180px" @keyup.enter="load" />
        <el-button type="primary" :icon="Search" @click="load">查询</el-button>
        <el-button :icon="Refresh" @click="() => { query.name = ''; load() }">重置</el-button>
      </div>

      <StateBlock v-if="loadError" type="error" :title="`报表数据源加载失败：${loadError}`">
        <el-button type="primary" @click="load">重试</el-button>
      </StateBlock>
      <template v-else>
      <DataTable :data="list" :loading="loading" stripe @refresh="load">
        <el-table-column prop="datasourceId" label="ID" width="80" />
        <el-table-column prop="name" label="名称" min-width="160" show-overflow-tooltip />
        <el-table-column prop="type" label="类型" width="100" />
        <el-table-column prop="url" label="连接地址" min-width="240" show-overflow-tooltip />
        <el-table-column prop="status" label="状态" width="90">
          <template #default="{ row }">
            <el-tag :type="row.status === '1' ? 'info' : 'success'" size="small">{{ row.status === '1' ? '停用' : '正常' }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="createTime" label="创建时间" width="170" />
        <el-table-column label="操作" width="240" align="center" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" size="small" @click="openEdit(row)">编辑</el-button>
            <el-button link type="success" size="small" @click="testConn(row)">连接测试</el-button>
            <el-popconfirm title="确认删除该数据源？" @confirm="remove(row)">
              <template #reference><el-button link type="danger" size="small">删除</el-button></template>
            </el-popconfirm>
          </template>
        </el-table-column>
      </DataTable>
      <pagination-bar v-model:current-page="query.pageNum" v-model:page-size="query.pageSize" :total="total" @change="load" />
      </template>
    </el-card>

    <el-dialog v-model="dialogVisible" :title="editing ? '编辑数据源' : '新增数据源'" width="560px">
      <el-form :model="form" label-width="90px">
        <el-form-item label="名称" required>
          <el-input v-model="form.name" />
        </el-form-item>
        <el-form-item label="类型">
          <el-select v-model="form.type" placeholder="请选择类型" clearable>
            <el-option v-for="opt in dbTypeOptions" :key="opt.value" :label="opt.label" :value="opt.value" />
          </el-select>
        </el-form-item>
        <el-form-item label="连接地址" required>
          <el-input v-model="form.url" placeholder="jdbc:mysql://host:3306/db" />
        </el-form-item>
        <el-form-item label="用户名">
          <el-input v-model="form.username" />
        </el-form-item>
        <el-form-item label="密码">
          <el-input v-model="form.password" type="password" show-password placeholder="留空表示不修改" />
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
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, onMounted } from 'vue'
import { Plus, Search, Refresh } from '@element-plus/icons-vue'
import ElMessage from 'element-plus/es/components/message/index'
import { listDatasources, addDatasource, editDatasource, deleteDatasource, testDatasource } from '@/api/modules/report'
import TitleArea from '@/components/business/TitleArea.vue'
import DataTable from '@/components/business/DataTable.vue'
import PaginationBar from '@/components/business/PaginationBar.vue'
import StateBlock from '@/components/common/StateBlock.vue'

defineOptions({ name: 'ReportDatasource' })

function errText(e: any, fallback: string): string {
  return e?.response?.data?.msg || e?.message || fallback
}

const dbTypeOptions = [
  { label: 'MySQL', value: 'MYSQL' },
  { label: 'Oracle', value: 'ORACLE' },
  { label: 'PostgreSQL', value: 'POSTGRESQL' },
  { label: 'SQL Server', value: 'SQLSERVER' }
]

const loading = ref(false)
const loadError = ref('')
const list = ref<any[]>([])
const total = ref(0)
const query = reactive({ pageNum: 1, pageSize: 15, name: '' })

const dialogVisible = ref(false)
const editing = ref(false)
const saving = ref(false)
const form = reactive<any>({ datasourceId: undefined, name: '', type: 'MYSQL', url: '', username: '', password: '', status: '0' })

async function load() {
  loading.value = true
  loadError.value = ''
  try {
    const res = await listDatasources({ pageNum: query.pageNum, pageSize: query.pageSize, name: query.name || undefined })
    const data = (res as any)?.data?.data
    list.value = data?.records || []
    total.value = data?.total ?? list.value.length
  } catch (e) {
    list.value = []
    total.value = 0
    loadError.value = errText(e, '报表数据源加载失败')
  } finally { loading.value = false }
}
function openAdd() {
  editing.value = false
  Object.assign(form, { datasourceId: undefined, name: '', type: 'MYSQL', url: '', username: '', password: '', status: '0' })
  dialogVisible.value = true
}
function openEdit(row: any) {
  editing.value = true
  Object.assign(form, { ...row, password: '' })
  dialogVisible.value = true
}
async function save() {
  if (!form.name || !form.url) { ElMessage.warning('请输入名称与连接地址'); return }
  saving.value = true
  try {
    if (editing.value) await editDatasource(form)
    else await addDatasource(form)
    ElMessage.success('已保存')
    dialogVisible.value = false
    await load()
  } catch (e) {
    ElMessage.error(errText(e, '保存失败'))
  } finally { saving.value = false }
}
async function remove(row: any) {
  try {
    await deleteDatasource(row.datasourceId)
    ElMessage.success('已删除')
    await load()
  } catch (e) { ElMessage.error(errText(e, '删除失败')) }
}
async function testConn(row: any) {
  try {
    await testDatasource(row.datasourceId)
    ElMessage.success('连接成功')
  } catch (e) { ElMessage.error(errText(e, '连接测试失败')) }
}
onMounted(load)
</script>

<style scoped>
.ds-page { padding: 20px; }
.card-head { display: flex; justify-content: space-between; align-items: center; }
.filters { display: flex; gap: 12px; margin-bottom: 16px; flex-wrap: wrap; align-items: center; }
</style>
