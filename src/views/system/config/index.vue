<template>
  <div class="page-container">
    <!-- 页面标题 -->
    <TitleArea title="参数配置" />

    <!-- 搜索区 -->
    <SearchArea :model="queryParams" @search="handleQuery" @reset="resetQuery">
      <el-form-item label="参数名称">
        <el-input v-model="queryParams.configName" placeholder="请输入" clearable style="width:160px" :aria-label="'参数名称'" @keyup.enter="handleQuery" />
      </el-form-item>
      <el-form-item label="参数键名">
        <el-input v-model="queryParams.configKey" placeholder="请输入" clearable style="width:160px" :aria-label="'参数键名'" @keyup.enter="handleQuery" />
      </el-form-item>
      <el-form-item label="系统内置">
        <el-select v-model="queryParams.configType" placeholder="全部" clearable style="width:120px" :aria-label="'系统内置'">
          <el-option label="是" value="Y" />
          <el-option label="否" value="N" />
        </el-select>
      </el-form-item>
    </SearchArea>

    <!-- 表格（含操作栏 + 骨架屏） -->
    <StateBlock v-if="loadError" type="error" :title="`参数列表加载失败：${loadError}`">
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
        <el-button v-permission="['system:config:add']" type="primary" :icon="Plus" @click="handleAdd">新增参数</el-button>
        <el-button v-permission="['system:config:export']" :icon="Download" @click="handleExport">导出</el-button>
        <el-button v-permission="['system:config:delete']" type="danger" :icon="Delete" :disabled="selectedIds.length === 0" @click="handleBatchDelete">批量删除</el-button>
        <el-button v-permission="['system:config:delete']" :icon="Refresh" @click="handleRefreshCache">清理缓存</el-button>
      </template>
      <el-table-column type="selection" width="45" align="center" />
      <el-table-column label="参数主键" prop="configId" width="90" align="center" />
      <el-table-column label="参数名称" prop="configName" min-width="160" show-overflow-tooltip />
      <el-table-column label="参数键名" prop="configKey" min-width="180" show-overflow-tooltip />
      <el-table-column label="参数键值" prop="configValue" min-width="180" show-overflow-tooltip />
      <el-table-column label="系统内置" width="100" align="center">
        <template #default="{ row }">
          <el-tag :type="row.configType === 'Y' ? 'warning' : 'success'" size="small">
            {{ row.configType === 'Y' ? '是' : '否' }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column label="备注" prop="remark" min-width="200" show-overflow-tooltip />
      <el-table-column label="创建时间" prop="createTime" width="170" />
      <el-table-column label="操作" width="160" align="center" fixed="right">
        <template #default="{ row }">
          <el-button v-permission="['system:config:update']" link type="primary" @click="handleEdit(row)">编辑</el-button>
          <el-button v-permission="['system:config:delete']" link type="danger" :disabled="row.configType === 'Y'" @click="handleDelete(row)">删除</el-button>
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
      <el-form ref="formRef" :model="form" :rules="rules" label-width="100px">
        <el-form-item label="参数名称" prop="configName">
          <el-input v-model="form.configName" placeholder="请输入参数名称" :aria-label="'参数名称'" />
        </el-form-item>
        <el-form-item label="参数键名" prop="configKey">
          <el-input v-model="form.configKey" placeholder="请输入参数键名" :aria-label="'参数键名'" />
        </el-form-item>
        <el-form-item label="参数键值" prop="configValue">
          <el-input v-model="form.configValue" placeholder="请输入参数键值" :aria-label="'参数键值'" />
        </el-form-item>
        <el-form-item label="系统内置" prop="configType">
          <el-radio-group v-model="form.configType">
            <el-radio value="Y">是</el-radio>
            <el-radio value="N">否</el-radio>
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
import { Plus, Delete, Download, Refresh } from '@element-plus/icons-vue'
import ElMessage from 'element-plus/es/components/message/index'
import ElMessageBox from 'element-plus/es/components/message-box/index'
import type { FormInstance, FormRules } from 'element-plus'
import {
  getConfigList, addConfig, updateConfig, deleteConfig, refreshConfigCache, exportConfig,
  type SysConfig, type ConfigQuery
} from '@/api/modules/config'
import { downloadBlob } from '@/utils/download'
import StateBlock from '@/components/common/StateBlock.vue'

// ========== 参数配置 ==========
const loading = ref(false)
const loadError = ref('')
const tableData = ref<SysConfig[]>([])
const total = ref(0)
const selectedIds = ref<number[]>([])

const queryParams = reactive<ConfigQuery>({ pageNum: 1, pageSize: 20 })

const dialogVisible = ref(false)
const dialogTitle = ref('')
const formRef = ref<FormInstance>()
const form = reactive<any>({ configId: undefined, configName: '', configKey: '', configValue: '', configType: 'N', remark: '' })
const rules: FormRules = {
  configName: [{ required: true, message: '请输入参数名称', trigger: 'blur' }],
  configKey: [{ required: true, message: '请输入参数键名', trigger: 'blur' }],
  configValue: [{ required: true, message: '请输入参数键值', trigger: 'blur' }]
}

function errText(e: any, fallback: string) {
  return e?.response?.data?.msg || e?.message || fallback
}
async function loadData() {
  loading.value = true
  loadError.value = ''
  try {
    const res = await getConfigList(queryParams)
    if (res.data?.code === 200) {
      const payload = res.data.data
      // Backend returns R<List<SysConfig>>: data is array directly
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
      throw new Error(res.data?.msg || '获取参数列表失败')
    }
  } catch (e: unknown) {
    tableData.value = []
    total.value = 0
    loadError.value = errText(e, '获取参数列表失败')
  }
  finally { loading.value = false }
}

function handleQuery() { queryParams.pageNum = 1; loadData() }
function resetQuery() { Object.assign(queryParams, { pageNum: 1, pageSize: 20, configName: undefined, configKey: undefined, configType: undefined }); loadData() }

function handleAdd() {
  dialogTitle.value = '新增参数'
  Object.assign(form, { configId: undefined, configName: '', configKey: '', configValue: '', configType: 'N', remark: '' })
  dialogVisible.value = true
}

function handleEdit(row: any) {
  dialogTitle.value = '编辑参数'
  Object.assign(form, { ...row })
  dialogVisible.value = true
}

async function handleSubmit() {
  await formRef.value?.validate()
  try {
    if (form.configId) { await updateConfig(form) } else { await addConfig(form) }
    ElMessage.success('保存成功')
    dialogVisible.value = false
    loadData()
  } catch (e: unknown) { ElMessage.error(e instanceof Error ? e.message : '保存失败') }
}

function handleSelectionChange(rows: SysConfig[]) {
  selectedIds.value = rows.map(r => r.configId!)
}

async function handleBatchDelete() {
  try {
    await ElMessageBox.confirm(`确认删除选中的 ${selectedIds.value.length} 条记录吗？`, '警告', { type: 'warning' })
  } catch {
    return
  }
  try {
    await deleteConfig(selectedIds.value.join(','))
    ElMessage.success('删除成功')
    loadData()
  } catch (e: unknown) {
    ElMessage.error(errText(e, '删除失败'))
  }
}

async function handleDelete(row: any) {
  try {
    await ElMessageBox.confirm(`确认删除参数「${row.configName}」吗？`, '警告', { type: 'warning' })
  } catch {
    return
  }
  try {
    await deleteConfig(String(row.configId))
    ElMessage.success('删除成功')
    loadData()
  } catch (e: unknown) {
    ElMessage.error(errText(e, '删除失败'))
  }
}

async function handleExport() {
  try {
    const data = await exportConfig(queryParams)
    downloadBlob(data.data, '参数配置列表.xlsx')
    ElMessage.success('导出成功')
  } catch (e: unknown) {
    ElMessage.error(e instanceof Error ? e.message : '导出失败')
  }
}

async function handleRefreshCache() {
  try {
    await refreshConfigCache()
    ElMessage.success('缓存已清理')
  } catch (e: unknown) { ElMessage.error(e instanceof Error ? e.message : '清理失败') }
}

loadData()
</script>

<style scoped>
.page-container { padding: 20px; }
</style>
