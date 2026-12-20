<template>
  <div class="page-container">
    <!-- 页面标题 -->
    <TitleArea title="部门管理" />
    <!-- 搜索栏 -->
    <!-- 搜索区 -->
    <SearchArea :model="queryParams" @search="handleQuery" @reset="resetQuery">
        <el-form-item label="部门名称">
          <el-input v-model="queryParams.deptName" placeholder="请输入" clearable style="width:160px" :aria-label="'部门名称'" @keyup.enter="handleQuery" />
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
    <StateBlock v-if="loadError" type="error" :title="`部门数据加载失败：${loadError}`">
      <el-button type="primary" @click="loadData">重试</el-button>
    </StateBlock>
    <template v-else>
    <DataTable
      :data="deptList"
      :loading="loading"
      stripe
      row-key="deptId"
      :tree-props="{ children: 'children', hasChildren: 'hasChildren' }"
      default-expand-all
      @refresh="loadData"
    >
      <template #toolbar>
        <el-button v-permission="['system:dept:add']" type="primary" :icon="Plus" @click="handleAdd(null)">新增部门</el-button>
        <el-button v-permission="['system:dept:export']" :icon="Download" @click="handleExport">导出</el-button>
      </template>
        <el-table-column label="部门名称" prop="deptName" min-width="200">
          <template #default="{ row }">
            <span>{{ row.deptName }}</span>
          </template>
        </el-table-column>
        <el-table-column label="部门编码" prop="deptId" width="100" align="center" />
        <el-table-column label="排序" prop="orderNum" width="80" align="center" />
        <el-table-column label="负责人" prop="leader" width="110" />
        <el-table-column label="联系电话" prop="phone" width="130" />
        <el-table-column label="邮箱" prop="email" min-width="160" show-overflow-tooltip />
        <el-table-column label="状态" width="80" align="center">
          <template #default="{ row }">
            <el-tag :type="row.status === '0' ? 'success' : 'danger'" size="small">
              {{ row.status === '0' ? '正常' : '停用' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="操作" width="200" align="center" fixed="right">
          <template #default="{ row }">
            <el-button v-permission="['system:dept:add']" link type="primary" @click="handleAdd(row)">新增</el-button>
            <el-button v-permission="['system:dept:update']" link type="primary" @click="handleEdit(row)">编辑</el-button>
            <el-button v-permission="['system:dept:delete']" link type="danger" @click="handleDelete(row)">删除</el-button>
          </template>
        </el-table-column>
    </DataTable>
    </template>
    <!-- 新增/编辑对话框 -->
    <el-dialog v-model="dialogVisible" :title="dialogTitle" width="560px" append-to-body>
      <el-form ref="formRef" :model="form" :rules="rules" label-width="100px">
        <el-form-item label="上级部门" prop="parentId">
          <el-tree-select
            v-model="form.parentId"
            :data="deptTree"
            :props="{ label: 'deptName', children: 'children' }"
            value-key="deptId"
            check-strictly
            placeholder="选择上级部门"
            clearable
            style="width: 100%"
            :aria-label="'上级部门'"
          />
        </el-form-item>
        <el-form-item label="部门名称" prop="deptName">
          <el-input v-model="form.deptName" placeholder="请输入部门名称" :aria-label="'部门名称'" />
        </el-form-item>
        <el-form-item label="显示顺序" prop="orderNum">
          <el-input-number v-model="form.orderNum" :min="0" :max="999" />
        </el-form-item>
        <el-form-item label="负责人" prop="leader">
          <el-input v-model="form.leader" placeholder="请输入负责人" :aria-label="'负责人'" />
        </el-form-item>
        <el-form-item label="联系电话" prop="phone">
          <el-input v-model="form.phone" placeholder="请输入联系电话" :aria-label="'联系电话'" />
        </el-form-item>
        <el-form-item label="邮箱" prop="email">
          <el-input v-model="form.email" placeholder="请输入邮箱" :aria-label="'邮箱'" />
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
  </div>
</template>
<script setup lang="ts">
import { ref, reactive } from 'vue'
import { Search, Refresh, Plus, Download } from '@element-plus/icons-vue'
import ElMessage from 'element-plus/es/components/message/index'
import ElMessageBox from 'element-plus/es/components/message-box/index'
import type { FormInstance, FormRules } from 'element-plus'
import { usePermissionStore } from '@/stores/permission'
import {
  getDeptTree, addDept, updateDept, deleteDept, exportDept,
  type SysDept, type DeptQuery
} from '@/api/modules/dept'
import { downloadBlob } from '@/utils/download'
import StateBlock from '@/components/common/StateBlock.vue'
const permStore = usePermissionStore()
const hasPermission = (perm: string) => permStore.hasPermission(perm)
const loading = ref(false)
const loadError = ref('')
const deptList = ref<SysDept[]>([])
const deptTree = ref<any[]>([])
const queryParams = reactive<DeptQuery>({ deptName: undefined, status: undefined })
const dialogVisible = ref(false)
const dialogTitle = ref('')
const formRef = ref<FormInstance>()
const form = reactive<any>({
  deptId: undefined, parentId: undefined, deptName: '',
  orderNum: 0, leader: '', phone: '', email: '', status: '0'
})
const rules: FormRules = {
  deptName: [{ required: true, message: '请输入部门名称', trigger: 'blur' }],
  orderNum: [{ required: true, message: '请输入排序', trigger: 'blur' }]
}
function errText(e: any, fallback: string) {
  return e?.response?.data?.msg || e?.message || fallback
}
async function loadData() {
  loading.value = true
  loadError.value = ''
  try {
    const res = await getDeptTree()
    if (res.data?.code !== 200) throw new Error(res.data?.msg || '获取部门数据失败')
    deptTree.value = res.data.data || []
    deptList.value = res.data.data || []
  } catch (e: unknown) {
    deptTree.value = []
    deptList.value = []
    loadError.value = errText(e, '获取部门数据失败')
  }
  finally { loading.value = false }
}
function handleQuery() { loadData() }
function resetQuery() {
  Object.assign(queryParams, { deptName: undefined, status: undefined })
  loadData()
}
function handleAdd(parent: any) {
  dialogTitle.value = '新增部门'
  Object.assign(form, { deptId: undefined, parentId: parent?.deptId || 0, deptName: '', orderNum: 0, leader: '', phone: '', email: '', status: '0' })
  dialogVisible.value = true
}
async function handleExport() {
  try {
    const data = await exportDept(queryParams)
    downloadBlob(data.data, '部门列表.xlsx')
    ElMessage.success('导出成功')
  } catch (e: unknown) {
    ElMessage.error(e instanceof Error ? e.message : '导出失败')
  }
}
function handleEdit(row: any) {
  dialogTitle.value = '编辑部门'
  Object.assign(form, { ...row })
  dialogVisible.value = true
}
async function handleSubmit() {
  await formRef.value?.validate()
  try {
    if (form.deptId) {
      await updateDept(form)
    } else {
      await addDept(form)
    }
    ElMessage.success('保存成功')
    dialogVisible.value = false
    loadData()
  } catch (e: unknown) { ElMessage.error(e instanceof Error ? e.message : '保存失败') }
}
async function handleDelete(row: any) {
  if (row.children?.length) {
    ElMessage.warning('请先删除子部门')
    return
  }
  try {
    await ElMessageBox.confirm(`确认删除部门「${row.deptName}」吗？`, '警告', { type: 'warning' })
  } catch {
    return
  }
  try {
    await deleteDept(row.deptId!)
    ElMessage.success('删除成功')
    loadData()
  } catch (e: unknown) {
    ElMessage.error(errText(e, '删除失败'))
  }
}
loadData()
</script>
<style scoped>
.page-container { padding: 20px; }
.tree-card :deep(.el-table__body-wrapper .el-table__row) { cursor: default; }
</style>
