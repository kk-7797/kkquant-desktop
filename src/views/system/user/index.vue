<template>
  <div class="page-container">
    <!-- 页面标题 -->
    <TitleArea title="用户管理" />

    <!-- 搜索区 -->
    <SearchArea ref="searchAreaRef" :model="queryParams" @search="handleQuery" @reset="resetQuery">
      <el-form-item label="登录账号">
        <el-input v-model="queryParams.loginName" placeholder="请输入" clearable style="width:140px" :aria-label="'登录账号'" @keyup.enter="handleQuery" />
      </el-form-item>
      <el-form-item label="用户名称">
        <el-input v-model="queryParams.userName" placeholder="请输入" clearable style="width:140px" :aria-label="'用户名称'" @keyup.enter="handleQuery" />
      </el-form-item>
      <el-form-item label="手机号码">
        <el-input v-model="queryParams.phonenumber" placeholder="请输入" clearable style="width:140px" :aria-label="'手机号码'" @keyup.enter="handleQuery" />
      </el-form-item>
      <el-form-item label="用户状态">
        <el-select v-model="queryParams.status" placeholder="全部" clearable style="width:120px" :aria-label="'用户状态'">
          <el-option label="正常" value="0" />
          <el-option label="停用" value="1" />
        </el-select>
      </el-form-item>
    </SearchArea>

    <!-- 表格（含操作栏 + 骨架屏） -->
    <StateBlock v-if="loadError" type="error" :title="`用户列表加载失败：${loadError}`">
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
        <el-button v-permission="['system:user:add']" type="primary" :icon="Plus" @click="handleAdd">新增</el-button>
        <el-button v-permission="['system:user:export']" :icon="Download" @click="handleExport">导出</el-button>
        <el-button v-permission="['system:user:delete']" type="danger" :icon="Delete" :disabled="selectedIds.length === 0" @click="handleBatchDelete">批量删除</el-button>
      </template>

      <el-table-column type="selection" width="45" align="center" />
      <el-table-column label="用户ID" prop="userId" width="90" align="center" />
      <el-table-column label="登录账号" prop="loginName" width="130" />
      <el-table-column label="用户名称" prop="userName" width="110" />
      <el-table-column label="部门" prop="deptName" width="150" show-overflow-tooltip />
      <el-table-column label="手机号" prop="phonenumber" width="130" />
      <el-table-column label="邮箱" prop="email" min-width="180" show-overflow-tooltip />
      <el-table-column label="状态" width="80" align="center">
        <template #default="{ row }">
          <el-switch
            v-model="row.status"
            active-value="0"
            inactive-value="1"
            v-permission="['system:user:update']"
            @change="handleStatusChange(row)"
          />
          <span v-if="!hasPermission('system:user:update')">
            <el-tag :type="row.status === '0' ? 'success' : 'danger'" size="small">
              {{ row.status === '0' ? '正常' : '停用' }}
            </el-tag>
          </span>
        </template>
      </el-table-column>
      <el-table-column label="创建时间" prop="createTime" width="170" />
      <el-table-column label="操作" width="260" align="center" fixed="right">
        <template #default="{ row }">
          <el-button v-permission="['system:user:update']" link type="primary" @click="handleEdit(row)">编辑</el-button>
          <el-button v-permission="['system:user:update']" link type="warning" @click="handleResetPwd(row)">重置密码</el-button>
          <el-button v-permission="['system:user:delete']" link type="danger" @click="handleDelete(row)">删除</el-button>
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
    <el-dialog v-model="dialogVisible" :title="dialogTitle" width="680px" append-to-body>
      <el-alert v-if="deptOptionsError" type="warning" :closable="false" show-icon :title="`部门选项读取失败：${deptOptionsError}`" style="margin-bottom: 12px">
        <el-button size="small" plain @click="loadDeptTree">重试</el-button>
      </el-alert>
      <el-alert v-if="allRolesError" type="warning" :closable="false" show-icon :title="`角色选项读取失败：${allRolesError}`" style="margin-bottom: 12px">
        <el-button size="small" plain @click="loadAllRoles">重试</el-button>
      </el-alert>
      <el-form ref="formRef" :model="form" :rules="rules" label-width="90px">
        <el-row :gutter="16">
          <el-col :span="12">
            <el-form-item label="登录账号" prop="loginName">
              <el-input v-model="form.loginName" placeholder="请输入登录账号" :disabled="!!form.userId" :aria-label="'登录账号'" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="用户名称" prop="userName">
              <el-input v-model="form.userName" placeholder="请输入用户名称" :aria-label="'用户名称'" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="部门" prop="deptId">
              <el-tree-select
                v-model="form.deptId"
                :data="deptTree"
                :props="{ label: 'deptName', children: 'children' }"
                value-key="deptId"
                check-strictly
                placeholder="选择部门"
                clearable
                style="width: 100%"
                :aria-label="'部门'"
              />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="手机号" prop="phonenumber">
              <el-input v-model="form.phonenumber" placeholder="请输入手机号" :aria-label="'手机号'" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="邮箱" prop="email">
              <el-input v-model="form.email" placeholder="请输入邮箱" :aria-label="'邮箱'" />
            </el-form-item>
          </el-col>
          <el-col :span="12">
            <el-form-item label="状态" prop="status">
              <el-radio-group v-model="form.status">
                <el-radio value="0">正常</el-radio>
                <el-radio value="1">停用</el-radio>
              </el-radio-group>
            </el-form-item>
          </el-col>
          <el-col :span="24">
            <el-form-item v-if="!form.userId" label="登录密码" prop="password">
              <el-input v-model="form.password" type="password" show-password placeholder="请输入登录密码" :aria-label="'登录密码'" />
            </el-form-item>
          </el-col>
          <el-col :span="24">
            <el-form-item label="角色分配" prop="roleIds">
              <el-select v-model="form.roleIds" multiple placeholder="选择角色" style="width: 100%" :aria-label="'角色分配'">
                <el-option v-for="r in allRoles" :key="r.roleId" :label="r.roleName" :value="r.roleId" />
              </el-select>
            </el-form-item>
          </el-col>
          <el-col :span="24">
            <el-form-item label="备注">
              <el-input v-model="form.remark" type="textarea" :rows="2" placeholder="请输入备注" :aria-label="'备注'" />
            </el-form-item>
          </el-col>
        </el-row>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" @click="handleSubmit">确定</el-button>
      </template>
    </el-dialog>

    <!-- 重置密码对话框 -->
    <el-dialog v-model="resetPwdVisible" title="重置密码" width="400px" append-to-body>
      <el-form :model="resetPwdForm" label-width="80px">
        <el-form-item label="用户名称">
          <el-input :model-value="resetPwdForm.userName" disabled :aria-label="'用户名称'" />
        </el-form-item>
        <el-form-item label="新密码" required>
          <el-input v-model="resetPwdForm.password" type="password" show-password placeholder="请输入新密码" :aria-label="'新密码'" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="resetPwdVisible = false">取消</el-button>
        <el-button type="primary" @click="handleResetPwdSubmit">确定</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, nextTick } from 'vue'
import { Search, Refresh, Plus, Download, Delete } from '@element-plus/icons-vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import type { FormInstance, FormRules } from 'element-plus'
import { usePermissionStore } from '@/stores/permission'
import {
  getUserList, addUser, updateUser, deleteUser, changeUserStatus, resetUserPwd,
  exportUser, getUser, type SysUser, type UserQuery
} from '@/api/modules/user'
import { getDeptTree } from '@/api/modules/dept'
import { getAllRoles } from '@/api/modules/role'
import StateBlock from '@/components/common/StateBlock.vue'

const permStore = usePermissionStore()
const hasPermission = (perm: string) => permStore.hasPermission(perm)

const loading = ref(false)
const loadError = ref('')
const tableData = ref<SysUser[]>([])
const total = ref(0)
const selectedIds = ref<number[]>([])
const searchAreaRef = ref()

const queryParams = reactive<UserQuery>({
  pageNum: 1, pageSize: 20,
  loginName: undefined, userName: undefined,
  status: undefined, phonenumber: undefined
})

// 部门树
const deptTree = ref<any[]>([])
const allRoles = ref<any[]>([])
const deptOptionsError = ref('')
const allRolesError = ref('')

// 对话框
const dialogVisible = ref(false)
const dialogTitle = ref('')
const formRef = ref<FormInstance>()
const form = reactive<any>({
  loginName: '', userName: '', deptId: undefined,
  phonenumber: '', email: '', status: '0',
  password: '', roleIds: [], remark: ''
})

const rules: FormRules = {
  loginName: [{ required: true, message: '请输入登录账号', trigger: 'blur' }],
  userName: [{ required: true, message: '请输入用户名称', trigger: 'blur' }],
  password: [{ required: true, message: '请输入登录密码', trigger: 'blur' }, { min: 5, message: '密码长度至少5位', trigger: 'blur' }]
}

// 重置密码
const resetPwdVisible = ref(false)
const resetPwdForm = reactive({ userId: 0, userName: '', password: '' })

function errText(e: any, fallback: string) {
  return e?.response?.data?.msg || e?.message || fallback
}
async function loadData() {
  loading.value = true
  loadError.value = ''
  try {
    const res = await getUserList(queryParams)
    if (res.data?.code !== 200) throw new Error(res.data?.msg || '获取用户列表失败')
    tableData.value = res.data.data?.records || []
    total.value = res.data.data?.total || 0
  } catch (e: unknown) {
    tableData.value = []
    total.value = 0
    loadError.value = errText(e, '获取用户列表失败')
  }
  finally { loading.value = false }
}

function handleQuery() { queryParams.pageNum = 1; loadData() }

function resetQuery() {
  nextTick(() => {
    // Use form reset functionality to clear all fields
    if (searchAreaRef.value?.formRef) {
      searchAreaRef.value.formRef.resetFields()
    }
    // Reset pagination and query parameters
    queryParams.pageNum = 1
    queryParams.pageSize = 20
    queryParams.loginName = undefined
    queryParams.userName = undefined
    queryParams.status = undefined
    queryParams.phonenumber = undefined
    handleQuery()
  })
}

function handleSelectionChange(rows: SysUser[]) {
  selectedIds.value = rows.map(r => r.userId!)
}

/** 默认表单快照，用于 resetFields 时的初始值基线 */
const DEFAULT_FORM = () => ({
  userId: undefined,
  loginName: '',
  userName: '',
  deptId: undefined,
  phonenumber: '',
  email: '',
  status: '0',
  password: '',
  roleIds: [],
  remark: '',
})

function handleAdd() {
  dialogTitle.value = '新增用户'
  Object.assign(form, DEFAULT_FORM())
  nextTick(() => {
    formRef.value?.clearValidate()
    formRef.value?.resetFields()
  })
  dialogVisible.value = true
}

async function handleEdit(row: any) {
  dialogTitle.value = '编辑用户'
  try {
    // 走详情接口拿完整字段（roleIds、deptId、remark），不能直接复用列表行（简版）
    const res = await getUser(row.userId!)
    if (res.data?.code === 200 && res.data.data) {
      const full: Record<string, unknown> = res.data.data
      Object.assign(form, {
        ...DEFAULT_FORM(),
        ...full,
        // 详情里可能是 roles[] 或者 roleIds[]，两者兜底
        roleIds: full.roleIds || ((full.roles as any[]) || []).map((r: any) => r.roleId) || [],
        password: '',  // 编辑时不显示密码
      })
    } else {
      // 详情失败时回退列表行数据，并明确提示用户可能不完整
      ElMessage.warning('用户详情加载失败，已回退列表数据')
      Object.assign(form, {
        ...DEFAULT_FORM(),
        ...row,
        password: '',
        roleIds: row.roleIds || [],
      })
    }
  } catch (e: unknown) {
    ElMessage.warning('用户详情加载失败，已回退列表数据')
    Object.assign(form, {
      ...DEFAULT_FORM(),
      ...row,
      password: '',
      roleIds: row.roleIds || [],
    })
  }
  nextTick(() => {
    // 只清除校验状态；不能用 resetFields()，它会把字段重置为表单项首次挂载时的值，
    // 从而清掉上面刚回填的详情数据（编辑弹窗打开前若开过新增弹窗，初始值是空）
    formRef.value?.clearValidate()
  })
  dialogVisible.value = true
}

async function handleSubmit() {
  try {
    await formRef.value?.validate()
    if (form.userId) {
      await updateUser(form)
    } else {
      await addUser(form)
    }
    ElMessage.success('保存成功')
    dialogVisible.value = false
    loadData()
  } catch (e: unknown) {
    // 表单验证错误：Element Plus validate 抛出的是 fields/errors 对象，不是 Error
    if (e && typeof e === 'object' && !(e as any).message) {
      ElMessage.warning('请检查必填项是否完整填写')
    } else {
      ElMessage.error(e instanceof Error ? e.message : '保存失败')
    }
  }
}

async function handleStatusChange(row: any) {
  try {
    await changeUserStatus(row.userId!, row.status!)
    ElMessage.success('状态修改成功')
  } catch { ElMessage.error('修改失败'); row.status = row.status === '0' ? '1' : '0' }
}

async function handleDelete(row: any) {
  try {
    await ElMessageBox.confirm(`确认删除用户「${row.userName}」吗？`, '警告', { type: 'warning' })
  } catch {
    return
  }
  try {
    await deleteUser(String(row.userId))
    ElMessage.success('删除成功')
    loadData()
  } catch (e: unknown) {
    ElMessage.error(errText(e, '删除失败，请重试'))
  }
}

async function handleBatchDelete() {
  try {
    await ElMessageBox.confirm(`确认删除选中的 ${selectedIds.value.length} 条记录吗？`, '警告', { type: 'warning' })
  } catch {
    return
  }
  try {
    await deleteUser(selectedIds.value.join(','))
    ElMessage.success('删除成功')
    loadData()
  } catch (e: unknown) {
    ElMessage.error(errText(e, '删除失败，请重试'))
  }
}

function handleResetPwd(row: any) {
  resetPwdForm.userId = row.userId!
  resetPwdForm.userName = row.userName
  resetPwdForm.password = ''
  resetPwdVisible.value = true
}

async function handleResetPwdSubmit() {
  if (!resetPwdForm.password || resetPwdForm.password.length < 5) {
    ElMessage.warning('密码长度至少5位')
    return
  }
  try {
    await resetUserPwd(resetPwdForm.userId, resetPwdForm.password)
    ElMessage.success('密码重置成功')
    resetPwdVisible.value = false
  } catch (e: unknown) { ElMessage.error(e instanceof Error ? e.message : '重置失败') }
}

function handleExport() {
  exportUser(queryParams).then(() => ElMessage.success('导出开始，请等待下载')).catch(() => ElMessage.error('导出失败'))
}

async function loadDeptTree() {
  deptOptionsError.value = ''
  try {
    const res = await getDeptTree()
    if (res.data?.code !== 200) throw new Error(res.data?.msg || '获取部门树失败')
    deptTree.value = res.data.data || []
  } catch (e: unknown) {
    deptTree.value = []
    deptOptionsError.value = errText(e, '获取部门树失败')
  }
}

async function loadAllRoles() {
  allRolesError.value = ''
  try {
    const res = await getAllRoles()
    if (res.data?.code !== 200) throw new Error(res.data?.msg || '获取角色列表失败')
    allRoles.value = res.data.data || []
  } catch (e: unknown) {
    allRoles.value = []
    allRolesError.value = errText(e, '获取角色列表失败')
  }
}

loadData()
loadDeptTree()
loadAllRoles()
</script>

<style scoped>
.page-container { padding: 20px; }
</style>
