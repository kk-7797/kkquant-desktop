<template>
  <div class="page-container">
    <!-- 页面标题 -->
    <TitleArea title="租户管理" />
    <!-- 搜索栏 -->
    <!-- 搜索区 -->
    <SearchArea :model="queryParams" @search="handleQuery" @reset="resetQuery">
        <el-form-item label="租户名称">
          <el-input v-model="queryParams.name" placeholder="请输入" clearable style="width:160px" :aria-label="'租户名称'" @keyup.enter="handleQuery" />
        </el-form-item>
        <el-form-item label="状态">
          <el-select v-model="queryParams.status" placeholder="全部" clearable style="width:120px" :aria-label="'状态'">
            <el-option label="正常" value="0" />
            <el-option label="停用" value="1" />
          </el-select>
        </el-form-item>
      </SearchArea>
    <!-- 操作栏 -->
    <!-- 表格（含操作栏 + 骨架屏） -->
    <StateBlock v-if="loadError" type="error" :title="`租户列表加载失败：${loadError}`">
      <el-button type="primary" @click="loadData">重试</el-button>
    </StateBlock>
    <template v-else>
    <DataTable
      :data="tableData"
      :loading="loading"
      stripe
      @selection-change="handleSelectionChange"
      @refresh="loadData"
    >
      <template #toolbar>
        <el-button v-permission="['system:tenant:add']" type="primary" :icon="Plus" @click="handleAdd">新增</el-button>
        <el-button :icon="Download" @click="handleExport">导出</el-button>
        <el-button v-permission="['system:tenant:remove']" type="danger" :icon="Delete" :disabled="selectedIds.length === 0" @click="handleBatchDelete">批量删除</el-button>
      </template>
    <!-- 骨架屏 -->
        <el-table-column type="selection" width="45" align="center" />
        <el-table-column label="ID" prop="id" width="90" align="center" />
        <el-table-column label="租户编码" prop="tenantCode" width="160" show-overflow-tooltip />
        <el-table-column label="租户名称" prop="tenantName" min-width="160" />
        <el-table-column label="联系人" prop="contactName" width="120" align="center" />
        <el-table-column label="联系电话" prop="contactPhone" width="130" align="center" />
        <el-table-column label="过期时间" prop="expireTime" width="170" align="center" />
        <el-table-column label="状态" width="100" align="center">
          <template #default="{ row }">
            <el-tag :type="getStatusTagType(row)" size="small">
              {{ getStatusLabel(row) }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="创建时间" prop="createTime" width="170" align="center" />
        <el-table-column label="操作" width="300" align="center" fixed="right">
          <template #default="{ row }">
            <el-button v-permission="['system:tenant:edit']" link type="primary" @click="handleEdit(row)">编辑</el-button>
            <el-button v-permission="['system:tenant:query']" link type="primary" @click="handleManageUsers(row)">
              <el-icon style="margin-right: 2px" aria-hidden="true"><UserFilled /></el-icon>用户
            </el-button>
            <el-button v-permission="['system:tenant:edit']" link :type="row.status === '0' ? 'warning' : 'success'" @click="handleToggleStatus(row)">
              {{ row.status === '0' ? '禁用' : '启用' }}
            </el-button>
            <el-button v-permission="['system:tenant:remove']" link type="danger" @click="handleDelete(row)">删除</el-button>
          </template>
        </el-table-column>
    </DataTable>

    <pagination-bar
        v-model:current-page="queryParams.pageNum"
        v-model:page-size="queryParams.pageSize"
        :total="total"
        @change="loadData"
      />
    </template>

    <!-- 新增/编辑对话框 -->
    <el-dialog v-model="dialogVisible" :title="dialogTitle" width="600px" append-to-body>
      <el-form ref="formRef" :model="form" :rules="rules" label-width="100px">
        <el-form-item label="租户编码" prop="tenantCode">
          <el-input v-model="form.tenantCode" placeholder="请输入租户编码" :disabled="!!form.id" :aria-label="'租户编码'" />
        </el-form-item>
        <el-form-item label="租户名称" prop="tenantName">
          <el-input v-model="form.tenantName" placeholder="请输入租户名称" :aria-label="'租户名称'" />
        </el-form-item>
        <el-form-item label="描述">
          <el-input v-model="form.tenantDesc" type="textarea" :rows="2" placeholder="请输入描述" :aria-label="'描述'" />
        </el-form-item>
        <el-form-item label="联系人" prop="contactName">
          <el-input v-model="form.contactName" placeholder="请输入联系人" :aria-label="'联系人'" />
        </el-form-item>
        <el-form-item label="手机号" prop="contactPhone">
          <el-input v-model="form.contactPhone" placeholder="请输入手机号" :aria-label="'手机号'" />
        </el-form-item>
        <el-form-item label="邮箱" prop="contactEmail">
          <el-input v-model="form.contactEmail" placeholder="请输入邮箱" :aria-label="'邮箱'" />
        </el-form-item>
        <el-form-item label="过期时间" prop="expireTime">
          <el-date-picker
            v-model="form.expireTime"
            type="datetime"
            placeholder="请选择过期时间"
            value-format="YYYY-MM-DD HH:mm:ss"
            style="width: 100%"
            :aria-label="'过期时间'"
          />
        </el-form-item>
        <el-form-item label="状态" prop="status">
          <el-radio-group v-model="form.status">
            <el-radio value="0">正常</el-radio>
            <el-radio value="1">停用</el-radio>
          </el-radio-group>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" @click="handleSubmit">确定</el-button>
      </template>
    </el-dialog>
    <!-- 租户用户管理抽屉 -->
    <TenantUserDialog
      v-model:visible="userDialogVisible"
      :tenant="currentTenant"
      :all-users="allUsers"
      :loading-users="loadingUsers"
      :users-error="allUsersError"
      @fetch-users="fetchTenantUsers"
      @add-users="handleBatchAddUsers"
      @remove-user="handleRemoveUser"
      @refresh-users="loadAllUsers"
    />
  </div>
</template>
<script setup lang="ts">
import { ref, reactive } from 'vue'
import { Search, Refresh, Plus, Download, Delete, UserFilled } from '@element-plus/icons-vue'
import TenantUserDialog from './components/TenantUserDialog.vue'
import ElMessage from 'element-plus/es/components/message/index'
import ElMessageBox from 'element-plus/es/components/message-box/index'
import type { FormInstance, FormRules } from 'element-plus'

import { downloadBlob } from '@/utils/download'
import {
  getTenantPage,
  addTenant,
  updateTenant,
  deleteTenant,
  enableTenant,
  disableTenant,
  getTenantUsers,
  batchAddTenantUsers,
  removeTenantUser,
  type TenantInfo,
  type TenantQuery
} from '@/api/modules/tenant'
import { getUserList, type SysUser } from '@/api/modules/user'
import StateBlock from '@/components/common/StateBlock.vue'
const loading = ref(false)
const loadError = ref('')
const tableData = ref<TenantInfo[]>([])
const total = ref(0)
const selectedIds = ref<string[]>([])
const queryParams = reactive<TenantQuery>({
  pageNum: 1,
  pageSize: 20,
  name: undefined,
  status: undefined
})
// 对话框
const dialogVisible = ref(false)
const dialogTitle = ref('')
const formRef = ref<FormInstance>()
const form = reactive<Partial<TenantInfo>>({
  id: undefined,
  tenantCode: '',
  tenantName: '',
  tenantDesc: '',
  contactName: '',
  contactPhone: '',
  contactEmail: '',
  expireTime: '',
  status: '0'
})
const rules: FormRules = {
  tenantCode: [{ required: true, message: '请输入租户编码', trigger: 'blur' }],
  tenantName: [{ required: true, message: '请输入租户名称', trigger: 'blur' }],
  contactPhone: [
    { pattern: /^1[3-9]\d{9}$/, message: '手机号格式不正确', trigger: 'blur' }
  ],
  contactEmail: [
    { type: 'email', message: '邮箱格式不正确', trigger: 'blur' }
  ],
  expireTime: [{ required: true, message: '请选择过期时间', trigger: 'change' }]
}
// 获取状态标签类型：正常=绿色，停用=红色，过期=橙色
function getStatusTagType(row: TenantInfo): 'info' | 'success' | 'danger' | 'warning' {
  if (row.expireTime && new Date(row.expireTime) < new Date()) {
    return 'warning'
  }
  return row.status === '0' ? 'success' : 'danger'
}
function getStatusLabel(row: TenantInfo): string {
  if (row.expireTime && new Date(row.expireTime) < new Date()) {
    return '已过期'
  }
  return row.status === '0' ? '正常' : '停用'
}
function errText(e: any, fallback: string) {
  return e?.response?.data?.msg || e?.message || fallback
}
async function loadData() {
  loading.value = true
  loadError.value = ''
  try {
    const res = await getTenantPage(queryParams)
    if (res.data?.code !== 200) throw new Error(res.data?.msg || '获取租户列表失败')
    tableData.value = res.data.data?.records || []
    total.value = res.data.data?.total || 0
  } catch (e: unknown) {
    tableData.value = []
    total.value = 0
    loadError.value = errText(e, '获取租户列表失败')
  } finally {
    loading.value = false
  }
}
function handleQuery() {
  queryParams.pageNum = 1
  loadData()
}
function resetQuery() {
  Object.assign(queryParams, { pageNum: 1, pageSize: 20, name: undefined, status: undefined })
  handleQuery()
}
function handleAdd() {
  dialogTitle.value = '新增租户'
  Object.assign(form, {
    id: undefined,
    tenantCode: '',
    tenantName: '',
    tenantDesc: '',
    contactName: '',
    contactPhone: '',
    contactEmail: '',
    expireTime: '',
    status: '0'
  })
  dialogVisible.value = true
}
function handleEdit(row: TenantInfo) {
  dialogTitle.value = '编辑租户'
  Object.assign(form, { ...row })
  dialogVisible.value = true
}
async function handleSubmit() {
  await formRef.value?.validate()
  try {
    if (form.id) {
      await updateTenant(form)
    } else {
      await addTenant(form)
    }
    ElMessage.success('保存成功')
    dialogVisible.value = false
    loadData()
  } catch (e: unknown) {
    ElMessage.error(e instanceof Error ? e.message : '保存失败')
  }
}
async function handleToggleStatus(row: TenantInfo) {
  const action = row.status === '0' ? disableTenant(row.id!) : enableTenant(row.id!)
  try {
    await action
    ElMessage.success(row.status === '0' ? '已禁用' : '已启用')
    loadData()
  } catch (e: unknown) {
    ElMessage.error(e instanceof Error ? e.message : '操作失败')
  }
}
// 租户用户管理 Dialog
const userDialogVisible = ref(false)
const currentTenant = ref<TenantInfo | null>(null)
function handleManageUsers(row: TenantInfo) {
  currentTenant.value = row
  userDialogVisible.value = true
}
async function handleDelete(row: TenantInfo) {
  try {
    await ElMessageBox.confirm(`确认删除租户「${row.tenantName}」吗？`, '警告', { type: 'warning' })
  } catch {
    return
  }
  try {
    await deleteTenant(row.id!)
    ElMessage.success('删除成功')
    loadData()
  } catch (e: unknown) {
    ElMessage.error(errText(e, '删除失败'))
  }
}
function handleSelectionChange(rows: TenantInfo[]) {
  selectedIds.value = rows.map(r => r.id!)
}
async function handleBatchDelete() {
  try {
    await ElMessageBox.confirm(`确认删除选中的 ${selectedIds.value.length} 条记录吗？`, '警告', { type: 'warning' })
  } catch {
    return
  }
  try {
    await Promise.all(selectedIds.value.map(id => deleteTenant(id)))
    ElMessage.success('批量删除成功')
    selectedIds.value = []
    loadData()
  } catch (e: unknown) {
    ElMessage.error(errText(e, '批量删除失败'))
  }
}
async function handleExport() {
  if (tableData.value.length === 0) {
    ElMessage.warning('暂无数据可导出')
    return
  }
  const exportData = tableData.value.map(item => ({
    'ID': item.id,
    '租户编码': item.tenantCode,
    '租户名称': item.tenantName,
    '描述': item.tenantDesc,
    '联系人': item.contactName,
    '联系电话': item.contactPhone,
    '邮箱': item.contactEmail,
    '过期时间': item.expireTime,
    '状态': getStatusLabel(item),
    '创建时间': item.createTime
  }))
  try {
    const ExcelJS = await import('exceljs')
    const wb = new ExcelJS.Workbook()
    const ws = wb.addWorksheet('租户列表')
    const keys = Object.keys(exportData[0] || {})
    ws.columns = keys.map(key => ({ header: key, key }))
    ws.addRows(exportData)
    const wbout = await wb.xlsx.writeBuffer()
    const blob = new Blob([wbout], { type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' })
    downloadBlob(blob, '租户列表.xlsx')
    ElMessage.success('导出成功')
  } catch (e: unknown) {
    ElMessage.error(errText(e, '导出失败'))
  }
}
// 全部用户列表（供用户管理面板选择）
const allUsers = ref<SysUser[]>([])
const loadingUsers = ref(false)
const allUsersError = ref('')
const tenantUserIds = ref<string[]>([])
async function fetchTenantUsers(tenantId: string, callback?: (users: any[], error?: string) => void) {
  try {
    const res = await getTenantUsers(tenantId)
    if (res.data?.code === 200) {
      const users = res.data.data || []
      tenantUserIds.value = users.map((u: Record<string, unknown>) => String(u.userId))
      callback?.(users)
      return users
    }
    throw new Error(res.data?.msg || '获取租户用户列表失败')
  } catch (e: unknown) {
    const msg = errText(e, '获取租户用户列表失败')
    ElMessage.error(msg)
    callback?.([], msg)
    return []
  }
}
async function handleBatchAddUsers(tenantId: string, userIds: string[], callback?: (success: boolean) => void) {
  try {
    await batchAddTenantUsers(tenantId, userIds)
    ElMessage.success(`成功添加 ${userIds.length} 个用户`)
    callback?.(true)
  } catch (e: unknown) {
    ElMessage.error(e instanceof Error ? e.message : '添加用户失败')
    callback?.(false)
  }
}
async function handleRemoveUser(tenantId: string, userId: string, callback?: (success: boolean) => void) {
  try {
    await removeTenantUser(tenantId, userId)
    ElMessage.success('移除成功')
    callback?.(true)
  } catch (e: unknown) {
    ElMessage.error(e instanceof Error ? e.message : '移除用户失败')
    callback?.(false)
  }
}
async function loadAllUsers() {
  loadingUsers.value = true
  allUsersError.value = ''
  try {
    const res = await getUserList({ pageNum: 1, pageSize: 1000 })
    if (res.data?.code !== 200) throw new Error(res.data?.msg || '获取用户列表失败')
    allUsers.value = res.data.data?.records || []
  } catch (e: unknown) {
    allUsers.value = []
    allUsersError.value = errText(e, '获取用户列表失败')
  } finally {
    loadingUsers.value = false
  }
}
loadData()
loadAllUsers()
</script>
<style scoped>
.page-container { padding: 20px; }
</style>
