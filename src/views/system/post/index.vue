<template>
  <div class="page-container">
    <!-- 页面标题 -->
    <TitleArea title="岗位管理" />
    <!-- 搜索栏 -->
    <!-- 搜索区 -->
    <SearchArea :model="queryParams" @search="handleQuery" @reset="resetQuery">
        <el-form-item label="岗位编码">
          <el-input v-model="queryParams.postCode" placeholder="请输入" clearable style="width:140px" :aria-label="'岗位编码'" @keyup.enter="handleQuery" />
        </el-form-item>
        <el-form-item label="岗位名称">
          <el-input v-model="queryParams.postName" placeholder="请输入" clearable style="width:140px" :aria-label="'岗位名称'" @keyup.enter="handleQuery" />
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
    <StateBlock v-if="loadError" type="error" :title="`岗位列表加载失败：${loadError}`">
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
        <el-button v-permission="['system:post:add']" type="primary" :icon="Plus" @click="handleAdd">新增</el-button>
        <el-button v-permission="['system:post:export']" :icon="Download" @click="handleExport">导出</el-button>
        <el-button v-permission="['system:post:delete']" type="danger" :icon="Delete" :disabled="selectedIds.length === 0" @click="handleBatchDelete">批量删除</el-button>
      </template>
        <el-table-column type="selection" width="45" align="center" />
        <el-table-column label="岗位编号" prop="postId" width="100" align="center" />
        <el-table-column label="岗位编码" prop="postCode" width="160" />
        <el-table-column label="岗位名称" prop="postName" min-width="150" />
        <el-table-column label="排序" prop="postSort" width="80" align="center" />
        <el-table-column label="状态" width="80" align="center">
          <template #default="{ row }">
            <el-tag :type="row.status === '0' ? 'success' : 'danger'" size="small">
              {{ row.status === '0' ? '正常' : '停用' }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="创建时间" prop="createTime" width="170" />
        <el-table-column label="操作" width="160" align="center" fixed="right">
          <template #default="{ row }">
            <el-button v-permission="['system:post:update']" link type="primary" @click="handleEdit(row)">编辑</el-button>
            <el-button v-permission="['system:post:delete']" link type="danger" @click="handleDelete(row)">删除</el-button>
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
    <el-dialog v-model="dialogVisible" :title="dialogTitle" width="480px" append-to-body>
      <el-form ref="formRef" :model="form" :rules="rules" label-width="90px">
        <el-form-item label="岗位编码" prop="postCode">
          <el-input v-model="form.postCode" placeholder="请输入岗位编码" :disabled="!!form.postId" :aria-label="'岗位编码'" />
        </el-form-item>
        <el-form-item label="岗位名称" prop="postName">
          <el-input v-model="form.postName" placeholder="请输入岗位名称" :aria-label="'岗位名称'" />
        </el-form-item>
        <el-form-item label="显示顺序" prop="postSort">
          <el-input-number v-model="form.postSort" :min="0" :max="999" />
        </el-form-item>
        <el-form-item label="状态" prop="status">
          <el-radio-group v-model="form.status">
            <el-radio value="0">正常</el-radio>
            <el-radio value="1">停用</el-radio>
          </el-radio-group>
        </el-form-item>
        <el-form-item label="备注">
          <el-input v-model="form.remark" type="textarea" :rows="2" placeholder="请输入备注" :aria-label="'备注'" />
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
import { Search, Refresh, Plus, Download, Delete } from '@element-plus/icons-vue'
import ElMessage from 'element-plus/es/components/message/index'
import ElMessageBox from 'element-plus/es/components/message-box/index'
import type { FormInstance, FormRules } from 'element-plus'
import { usePermissionStore } from '@/stores/permission'
import { getPostList, addPost, updatePost, deletePost, exportPost, type SysPost, type PostQuery } from '@/api/modules/post'
import { downloadBlob } from '@/utils/download'
import StateBlock from '@/components/common/StateBlock.vue'
const permStore = usePermissionStore()
const hasPermission = (perm: string) => permStore.hasPermission(perm)
const loading = ref(false)
const loadError = ref('')
const tableData = ref<SysPost[]>([])
const total = ref(0)
const selectedIds = ref<number[]>([])
const queryParams = reactive<PostQuery>({ pageNum: 1, pageSize: 20 })
const dialogVisible = ref(false)
const dialogTitle = ref('')
const formRef = ref<FormInstance>()
const form = reactive<any>({ postId: undefined, postCode: '', postName: '', postSort: 0, status: '0', remark: '' })
const rules: FormRules = {
  postCode: [{ required: true, message: '请输入岗位编码', trigger: 'blur' }],
  postName: [{ required: true, message: '请输入岗位名称', trigger: 'blur' }],
  postSort: [{ required: true, message: '请输入排序', trigger: 'blur' }]
}
function errText(e: any, fallback: string) {
  return e?.response?.data?.msg || e?.message || fallback
}
async function loadData() {
  loading.value = true
  loadError.value = ''
  try {
    const res = await getPostList(queryParams)
    if (res.data?.code === 200) {
      const payload = res.data.data
      // Backend returns R<List<SysPost>>: data is array directly
      if (Array.isArray(payload)) {
        tableData.value = payload
        total.value = payload.length
      } else if (payload?.records) {
        tableData.value = payload.records || []
        total.value = payload.total ?? payload.records.length
      } else {
        tableData.value = []
        total.value = 0
      }
    } else {
      throw new Error(res.data?.msg || '获取岗位列表失败')
    }
  } catch (e: unknown) {
    tableData.value = []
    total.value = 0
    loadError.value = errText(e, '获取岗位列表失败')
  }
  finally { loading.value = false }
}
function handleQuery() { queryParams.pageNum = 1; loadData() }
function resetQuery() { Object.assign(queryParams, { pageNum: 1, pageSize: 20 }); loadData() }
function handleAdd() {
  dialogTitle.value = '新增岗位'
  Object.assign(form, { postId: undefined, postCode: '', postName: '', postSort: 0, status: '0', remark: '' })
  dialogVisible.value = true
}
async function handleExport() {
  try {
    const data = await exportPost(queryParams)
    downloadBlob(data.data, '岗位列表.xlsx')
    ElMessage.success('导出成功')
  } catch (e: unknown) {
    ElMessage.error(e instanceof Error ? e.message : '导出失败')
  }
}
function handleSelectionChange(rows: SysPost[]) {
  selectedIds.value = rows.map(r => r.postId!)
}
async function handleBatchDelete() {
  try {
    await ElMessageBox.confirm(`确认删除选中的 ${selectedIds.value.length} 条记录吗？`, '警告', { type: 'warning' })
  } catch {
    return
  }
  try {
    await deletePost(selectedIds.value.join(','))
    ElMessage.success('删除成功')
    loadData()
  } catch (e: unknown) {
    ElMessage.error(errText(e, '删除失败'))
  }
}
function handleEdit(row: any) {
  dialogTitle.value = '编辑岗位'
  Object.assign(form, { ...row })
  dialogVisible.value = true
}
async function handleSubmit() {
  await formRef.value?.validate()
  try {
    if (form.postId) { await updatePost(form) } else { await addPost(form) }
    ElMessage.success('保存成功')
    dialogVisible.value = false
    loadData()
  } catch (e: unknown) { ElMessage.error(e instanceof Error ? e.message : '保存失败') }
}
async function handleDelete(row: any) {
  try {
    await ElMessageBox.confirm(`确认删除岗位「${row.postName}」吗？`, '警告', { type: 'warning' })
  } catch {
    return
  }
  try {
    await deletePost(String(row.postId))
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
</style>
