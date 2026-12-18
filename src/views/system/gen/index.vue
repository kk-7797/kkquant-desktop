<template>
  <div class="page-container">
    <!-- 页面标题 -->
    <TitleArea title="代码生成" />
    <el-tabs v-model="activeTab" type="border-card">
      <el-tab-pane label="表配置" name="config">
        <!-- 搜索区 -->
    <SearchArea :model="queryParams" @search="handleQuery" @reset="resetQuery">
            <el-form-item label="表名">
              <el-input v-model="queryParams.tableName" placeholder="请输入" clearable style="width:180px"
                :aria-label="'表名'" @keyup.enter="handleQuery" />
            </el-form-item>
          </SearchArea>
        <!-- 表格（含操作栏 + 骨架屏） -->
    <DataTable
      :data="tableData"
      :loading="loading"
      stripe
      @refresh="loadData"
    >
      <template #toolbar>
        <el-button v-permission="['system:gen:add']" type="primary" :icon="Plus" @click="handleImport">
              导入表
            </el-button>
      </template>
            <el-table-column label="ID" prop="tableId" width="80" align="center" />
            <el-table-column label="表名" prop="tableName" min-width="180" show-overflow-tooltip />
            <el-table-column label="表描述" prop="tableComment" min-width="140" show-overflow-tooltip />
            <el-table-column label="类名" prop="className" min-width="140" show-overflow-tooltip />
            <el-table-column label="模块" prop="moduleName" width="100" />
            <el-table-column label="创建时间" prop="createTime" width="170" />
            <el-table-column label="操作" width="280" align="center" fixed="right">
              <template #default="{ row }">
                <el-button link type="primary" :icon="View" @click="handlePreview(row)">预览</el-button>
                <el-button link type="primary" :icon="Edit" @click="handleEdit(row)">修改</el-button>
                <el-button link type="success" :icon="Download" @click="handleGenerate(row)">生成</el-button>
                <el-button link type="danger" :icon="Delete" @click="handleDelete(row)">删除</el-button>
              </template>
            </el-table-column>
    </DataTable>
    <pagination-bar
        v-model:current-page="queryParams.pageNum"
        v-model:page-size="queryParams.pageSize"
        :total="total"
        @change="loadData"
      />
      </el-tab-pane>
      <el-tab-pane label="数据库表" name="db">
      <DataTable :data="dbTableData" :loading="dbLoading" stripe border>
            <el-table-column label="表名" prop="tableName" min-width="200" show-overflow-tooltip />
            <el-table-column label="表描述" prop="tableComment" min-width="200" show-overflow-tooltip />
            <el-table-column label="操作" min-width="120" align="center">
              <template #default="{ row }">
                <el-button v-permission="['system:gen:add']" link type="primary" :icon="Plus"
                  @click="handleImportTable(row)">导入</el-button>
              </template>
            </el-table-column>
          </DataTable>
      </el-tab-pane>
    </el-tabs>
    <el-dialog v-model="previewVisible" title="代码预览" width="80%" top="5vh" append-to-body>
      <el-tabs v-model="previewTab" type="border-card">
        <el-tab-pane v-for="(content, name) in previewData" :key="name" :label="name" :name="name">
          <pre class="code-preview"><code>{{ content }}</code></pre>
        </el-tab-pane>
      </el-tabs>
    </el-dialog>
    <el-dialog v-model="editVisible" title="修改表配置" width="600px" append-to-body>
      <el-form :model="editForm" label-width="100px">
        <el-form-item label="表名">
          <el-input v-model="editForm.tableName" disabled :aria-label="'表名'" />
        </el-form-item>
        <el-form-item label="表描述">
          <el-input v-model="editForm.tableComment" :aria-label="'表描述'" />
        </el-form-item>
        <el-form-item label="类名">
          <el-input v-model="editForm.className" :aria-label="'类名'" />
        </el-form-item>
        <el-form-item label="包路径">
          <el-input v-model="editForm.packageName" :aria-label="'包路径'" />
        </el-form-item>
        <el-form-item label="模块名">
          <el-input v-model="editForm.moduleName" :aria-label="'模块名'" />
        </el-form-item>
        <el-form-item label="业务名">
          <el-input v-model="editForm.businessName" :aria-label="'业务名'" />
        </el-form-item>
        <el-form-item label="功能名">
          <el-input v-model="editForm.functionName" :aria-label="'功能名'" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="editVisible = false">取消</el-button>
        <el-button type="primary" @click="submitEdit">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>
<script setup lang="ts">
import { ref, reactive, onMounted } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Search, Refresh, Plus, View, Edit, Download, Delete } from '@element-plus/icons-vue'
import {
  getGenPage, getGenById, listDbTables, importTable,
  updateGen, deleteGen, previewCode, generateCode,
  type GenTable, type GenQuery
} from '@/api/modules/gen'
const activeTab = ref('config')
const loading = ref(false)
const dbLoading = ref(false)
const tableData = ref<GenTable[]>([])
const dbTableData = ref<any[]>([])
const total = ref(0)
const queryParams = reactive<GenQuery>({
  pageNum: 1,
  pageSize: 10,
  tableName: ''
})
const previewVisible = ref(false)
const previewData = ref<Record<string, string>>({})
const previewTab = ref('')
const editVisible = ref(false)
const editForm = reactive<GenTable>({} as GenTable)
const loadData = async () => {
  loading.value = true
  try {
    const res = await getGenPage(queryParams)
    tableData.value = res.data.records || []
    total.value = res.data.total || 0
  } finally {
    loading.value = false
  }
}
const loadDbTables = async () => {
  dbLoading.value = true
  try {
    const res = await listDbTables()
    dbTableData.value = res.data || []
  } finally {
    dbLoading.value = false
  }
}
const handleQuery = () => {
  queryParams.pageNum = 1
  loadData()
}
const resetQuery = () => {
  queryParams.tableName = ''
  handleQuery()
}
const handleImport = () => {
  activeTab.value = 'db'
  loadDbTables()
}
const handleImportTable = async (row: any) => {
  await ElMessageBox.confirm(`确认导入表 ${row.tableName} ?`, '提示', { type: 'warning' })
  const res = await importTable(row.tableName)
  ElMessage.success('导入成功')
  activeTab.value = 'config'
  loadData()
}
const handlePreview = async (row: any) => {
  const res = await previewCode(row.tableId!)
  previewData.value = res.data || {}
  previewTab.value = Object.keys(previewData.value)[0] || ''
  previewVisible.value = true
}
const handleEdit = async (row: any) => {
  const res = await getGenById(row.tableId!)
  Object.assign(editForm, res.data)
  editVisible.value = true
}
const submitEdit = async () => {
  await updateGen(editForm)
  ElMessage.success('修改成功')
  editVisible.value = false
  loadData()
}
const handleGenerate = async (row: any) => {
  await ElMessageBox.confirm(`确认为表 ${row.tableName} 生成代码?`, '提示', { type: 'warning' })
  const res = await generateCode(row.tableId!)
  ElMessage.success(`已生成 ${res.data.length} 个文件`)
}
const handleDelete = async (row: any) => {
  await ElMessageBox.confirm(`确认删除表 ${row.tableName} 的配置?`, '提示', { type: 'warning' })
  await deleteGen(row.tableId!)
  ElMessage.success('删除成功')
  loadData()
}
onMounted(() => {
  loadData()
})
</script>
<style scoped>
.code-preview {
  background: var(--kk-bg-card);
  color: var(--kk-text-primary);
  padding: 16px;
  border-radius: var(--kk-radius-xs);
  overflow: auto;
  max-height: 60vh;
  font-family: 'Consolas', 'Monaco', monospace;
  font-size: var(--font-size-sm);
  line-height: 1.6;
}
</style>