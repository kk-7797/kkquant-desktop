<template>
  <div class="data-permission-page">
    <TitleArea title="数据源权限" subtitle="按租户/角色/数据源的访问授权管理（DataSourcePermissionController /data/permission/v1）" />

    <el-card shadow="never">
      <div class="filters">
        <el-input v-model="query.tenantId" placeholder="租户ID" clearable style="width:140px" @keyup.enter="load" />
        <el-input v-model="query.roleId" placeholder="角色ID" clearable style="width:140px" @keyup.enter="load" />
        <el-input v-model="query.sourceId" placeholder="数据源ID" clearable style="width:140px" @keyup.enter="load" />
        <el-button type="primary" :icon="Search" @click="load">查询</el-button>
        <el-button :icon="Refresh" @click="reset">重置</el-button>
        <el-button type="success" :icon="Plus" @click="openCreate">新增授权</el-button>
      </div>

      <StateBlock v-if="loadError" type="error" :title="`数据源权限加载失败：${loadError}`">
        <el-button type="primary" @click="load">重试</el-button>
      </StateBlock>
      <template v-else>
      <DataTable :data="list" :loading="loading" stripe @refresh="load">
        <el-table-column prop="permissionId" label="ID" width="90" />
        <el-table-column prop="tenantId" label="租户ID" width="140" />
        <el-table-column prop="roleId" label="角色ID" width="100" />
        <el-table-column prop="sourceId" label="数据源ID" width="100" />
        <el-table-column prop="accessMode" label="访问模式" width="120">
          <template #default="{ row }"><el-tag size="small">{{ row.accessMode }}</el-tag></template>
        </el-table-column>
        <el-table-column prop="quotaOverrideJson" label="配额覆盖" min-width="200" show-overflow-tooltip />
        <el-table-column label="操作" width="160" align="center" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" size="small" @click="openEdit(row)">编辑</el-button>
            <el-popconfirm title="确认删除？" @confirm="remove(row)">
              <template #reference><el-button link type="danger" size="small">删除</el-button></template>
            </el-popconfirm>
          </template>
        </el-table-column>
      </DataTable>
      <pagination-bar v-model:current-page="query.pageNum" v-model:page-size="query.pageSize" :total="total" @change="load" />
      </template>
    </el-card>

    <el-dialog v-model="dialogVisible" :title="editing ? '编辑授权' : '新增授权'" width="520px" append-to-body>
      <el-form :model="form" label-width="100px">
        <el-form-item label="租户ID" required><el-input v-model="form.tenantId" /></el-form-item>
        <el-form-item label="角色ID" required><el-input v-model.number="form.roleId" type="number" /></el-form-item>
        <el-form-item label="数据源ID" required><el-input v-model.number="form.sourceId" type="number" /></el-form-item>
        <el-form-item label="访问模式">
          <el-select v-model="form.accessMode" style="width:100%">
            <el-option label="READ" value="READ" /><el-option label="WRITE" value="WRITE" /><el-option label="ADMIN" value="ADMIN" />
          </el-select>
        </el-form-item>
        <el-form-item label="配额覆盖(JSON)"><el-input v-model="form.quotaOverrideJson" type="textarea" :rows="3" placeholder='{"maxRows":1000}' /></el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible=false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="save">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, onMounted } from 'vue'
import { Search, Refresh, Plus } from '@element-plus/icons-vue'
import ElMessage from 'element-plus/es/components/message/index'
import { permissionPage, createPermission, updatePermission, deletePermission } from '@/api/modules/data'
import TitleArea from '@/components/business/TitleArea.vue'
import DataTable from '@/components/business/DataTable.vue'
import PaginationBar from '@/components/business/PaginationBar.vue'
import StateBlock from '@/components/common/StateBlock.vue'

defineOptions({ name: 'DataPermissionIndex' })

function errText(e: any, fallback: string): string {
  return e?.response?.data?.msg || e?.message || fallback
}

const loading = ref(false)
const loadError = ref('')
const list = ref<any[]>([])
const total = ref(0)
const query = reactive({ pageNum: 1, pageSize: 15, tenantId: '', roleId: '', sourceId: '' })

const dialogVisible = ref(false)
const editing = ref(false)
const saving = ref(false)
const form = reactive<any>({ permissionId: undefined, tenantId: '', roleId: undefined, sourceId: undefined, accessMode: 'READ', quotaOverrideJson: '' })

async function load() {
  loading.value = true
  loadError.value = ''
  try {
    const r = await permissionPage({
      pageNum: query.pageNum, pageSize: query.pageSize,
      tenantId: query.tenantId || undefined,
      roleId: query.roleId ? Number(query.roleId) : undefined,
      sourceId: query.sourceId ? Number(query.sourceId) : undefined
    })
    const d = (r as any)?.data?.data
    list.value = d?.records || []
    total.value = d?.total ?? list.value.length
  } catch (e) {
    list.value = []
    total.value = 0
    loadError.value = errText(e, '数据源权限加载失败')
  } finally { loading.value = false }
}
function reset() { query.tenantId = ''; query.roleId = ''; query.sourceId = ''; load() }
function openCreate() {
  editing.value = false
  Object.assign(form, { permissionId: undefined, tenantId: '', roleId: undefined, sourceId: undefined, accessMode: 'READ', quotaOverrideJson: '' })
  dialogVisible.value = true
}
function openEdit(row: any) {
  editing.value = true
  Object.assign(form, { ...row })
  dialogVisible.value = true
}
async function save() {
  if (!form.tenantId || form.roleId == null || form.sourceId == null) { ElMessage.warning('请填写租户/角色/数据源'); return }
  saving.value = true
  try {
    if (editing.value && form.permissionId != null) await updatePermission(form.permissionId, form)
    else await createPermission(form)
    ElMessage.success('已保存'); dialogVisible.value = false; await load()
  } catch (e) {
    ElMessage.error(errText(e, '保存失败'))
  } finally { saving.value = false }
}
async function remove(row: any) {
  try { await deletePermission(row.permissionId); ElMessage.success('已删除'); await load() } catch (e) { ElMessage.error(errText(e, '删除失败')) }
}

onMounted(load)
</script>

<style scoped>
.data-permission-page { padding: 20px; }
.filters { display: flex; gap: 12px; margin-bottom: 16px; flex-wrap: wrap; align-items: center; }
</style>
