<template>
  <div class="page-container">
    <!-- 页面标题 -->
    <TitleArea title="字典管理" />

    <!-- 搜索区 -->
    <SearchArea :model="queryParams" @search="handleQuery" @reset="resetQuery">
      <el-form-item label="字典名称">
        <el-input v-model="queryParams.dictName" placeholder="请输入" clearable style="width:140px" :aria-label="'字典名称'" @keyup.enter="handleQuery" />
      </el-form-item>
      <el-form-item label="字典类型">
        <el-input v-model="queryParams.dictType" placeholder="请输入" clearable style="width:140px" :aria-label="'字典类型'" @keyup.enter="handleQuery" />
      </el-form-item>
      <el-form-item label="状态">
        <el-select v-model="queryParams.status" placeholder="全部" clearable style="width:120px" :aria-label="'状态'">
          <el-option label="正常" value="0" />
          <el-option label="停用" value="1" />
        </el-select>
      </el-form-item>
      <template #extra-actions>
        <el-button :icon="Delete" v-permission="['system:dict:delete']" @click="handleRefreshCache">清理缓存</el-button>
      </template>
    </SearchArea>

    <!-- 表格（含操作栏 + 骨架屏） -->
    <StateBlock v-if="loadError" type="error" :title="`字典列表加载失败：${loadError}`">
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
        <el-button v-permission="['system:dict:add']" type="primary" :icon="Plus" @click="handleAdd">新增字典</el-button>
        <el-button v-permission="['system:dict:export']" :icon="Download" @click="handleExportType">导出</el-button>
        <el-button v-permission="['system:dict:delete']" type="danger" :icon="Delete" :disabled="selectedIds.length === 0" @click="handleBatchDelete">批量删除</el-button>
      </template>
      <el-table-column type="selection" width="45" align="center" />
      <el-table-column label="字典编号" prop="dictId" width="100" align="center" />
      <el-table-column label="字典名称" prop="dictName" min-width="140" />
      <el-table-column label="字典类型" width="160">
        <template #default="{ row }">
          <el-link type="primary" @click="handleData(row)">{{ row.dictType }}</el-link>
        </template>
      </el-table-column>
      <el-table-column label="状态" width="80" align="center">
        <template #default="{ row }">
          <StatusTag :status="row.status" :map="DICT_STATUS_MAP" />
        </template>
      </el-table-column>
      <el-table-column label="备注" prop="remark" min-width="200" show-overflow-tooltip />
      <el-table-column label="创建时间" prop="createTime" width="170" />
      <el-table-column label="操作" width="240" align="center" fixed="right">
        <template #default="{ row }">
          <el-button v-permission="['system:dict:update']" link type="primary" @click="handleEdit(row)">编辑</el-button>
          <el-button link type="primary" @click="handleData(row)">字典数据</el-button>
          <el-button v-permission="['system:dict:delete']" link type="danger" @click="handleDelete(row)">删除</el-button>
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
        <el-form-item label="字典名称" prop="dictName">
          <el-input v-model="form.dictName" placeholder="请输入字典名称" :aria-label="'字典名称'" />
        </el-form-item>
        <el-form-item label="字典类型" prop="dictType">
          <el-input v-model="form.dictType" placeholder="请输入字典类型" :disabled="!!form.dictId" :aria-label="'字典类型'" />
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

    <!-- 字典数据对话框 -->
    <el-dialog v-model="dataDialogVisible" :title="`字典数据 - ${currentDictType}`" width="900px" append-to-body>
      <!-- 数据操作栏 -->
      <div class="table-toolbar">
        <div class="left">
          <el-button v-permission="['system:dict:add']" type="primary" :icon="Plus" @click="handleAddData">新增数据</el-button>
          <el-button v-permission="['system:dict:export']" :icon="Download" @click="handleExportData">导出</el-button>
          <el-button v-permission="['system:dict:delete']" type="danger" :icon="Delete" :disabled="selectedDataIds.length === 0" @click="handleBatchDeleteData">批量删除</el-button>
        </div>
        <div class="right">
          <el-button :icon="Refresh" circle aria-label="刷新字典数据" @click="loadDictData" />
        </div>
      </div>
      <!-- 数据表格 -->
      <StateBlock v-if="dataError" type="error" :title="`字典数据加载失败：${dataError}`">
          <el-button type="primary" @click="loadDictData">重试</el-button>
        </StateBlock>
        <template v-else>
        <DataTable :data="dataTable" :loading="dataLoading" stripe border size="small" @selection-change="handleDataSelectionChange">
        <el-table-column type="selection" width="45" align="center" />
        <el-table-column label="字典编码" prop="dictCode" width="100" align="center" />
        <el-table-column label="字典标签" prop="dictLabel" min-width="140" />
        <el-table-column label="字典键值" prop="dictValue" min-width="140" />
        <el-table-column label="排序" prop="dictSort" width="70" align="center" />
        <el-table-column label="状态" width="80" align="center">
          <template #default="{ row }">
            <StatusTag :status="row.status" :map="DICT_STATUS_MAP" />
          </template>
        </el-table-column>
        <el-table-column label="默认值" prop="isDefault" width="80" align="center">
          <template #default="{ row }">
            <el-tag v-if="row.isDefault === 'Y'" type="success" size="small">是</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="操作" min-width="160" align="center">
          <template #default="{ row }">
            <el-button v-permission="['system:dict:update']" link type="primary" size="small" @click="handleEditData(row)">编辑</el-button>
            <el-button v-permission="['system:dict:delete']" link type="danger" size="small" @click="handleDeleteData(row)">删除</el-button>
          </template>
        </el-table-column>
      </DataTable>
      <pagination-bar
        v-model:current-page="dataParams.pageNum"
        v-model:page-size="dataParams.pageSize"
        :total="dataTotal"
        @change="loadDictData"
      />
      </template>
    </el-dialog>

    <!-- 字典数据新增/编辑对话框 -->
    <el-dialog v-model="dataFormVisible" :title="dataFormTitle" width="480px" append-to-body>
      <el-form ref="dataFormRef" :model="dataForm" :rules="dataRules" label-width="90px">
        <el-form-item label="字典标签" prop="dictLabel">
          <el-input v-model="dataForm.dictLabel" placeholder="请输入字典标签" :aria-label="'字典标签'" />
        </el-form-item>
        <el-form-item label="字典键值" prop="dictValue">
          <el-input v-model="dataForm.dictValue" placeholder="请输入字典键值" :aria-label="'字典键值'" />
        </el-form-item>
        <el-form-item label="显示顺序" prop="dictSort">
          <el-input-number v-model="dataForm.dictSort" :min="0" :max="999" />
        </el-form-item>
        <el-form-item label="状态" prop="status">
          <el-radio-group v-model="dataForm.status">
            <el-radio value="0">正常</el-radio>
            <el-radio value="1">停用</el-radio>
          </el-radio-group>
        </el-form-item>
        <el-form-item label="默认值">
          <el-radio-group v-model="dataForm.isDefault">
            <el-radio value="Y">是</el-radio>
            <el-radio value="N">否</el-radio>
          </el-radio-group>
        </el-form-item>
        <el-form-item label="备注">
          <el-input v-model="dataForm.remark" type="textarea" :rows="2" placeholder="请输入备注" :aria-label="'备注'" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dataFormVisible = false">取消</el-button>
        <el-button type="primary" @click="handleDataSubmit">确定</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive } from 'vue'
import { Search, Refresh, Plus, Delete, Download } from '@element-plus/icons-vue'
import ElMessage from 'element-plus/es/components/message/index'
import ElMessageBox from 'element-plus/es/components/message-box/index'
import type { FormInstance, FormRules } from 'element-plus'
import { usePermissionStore } from '@/stores/permission'
import {
  getDictTypeList, addDictType, updateDictType, deleteDictType, refreshDictCache, exportDictType,
  getDictDataList, addDictData, updateDictData, deleteDictData, exportDictData,
  type SysDictType, type DictTypeQuery, type SysDictData, type DictDataQuery
} from '@/api/modules/dict'
import { downloadBlob } from '@/utils/download'
import StateBlock from '@/components/common/StateBlock.vue'

const permStore = usePermissionStore()
const hasPermission = (perm: string) => permStore.hasPermission(perm)

const DICT_STATUS_MAP: Record<string, { text: string; tone: 'ok' | 'warn' | 'error' | 'muted' }> = {
  '0': { text: '正常', tone: 'ok' },
  '1': { text: '停用', tone: 'muted' },
}

// ========== 字典类型 ==========
const loading = ref(false)
const loadError = ref('')
const tableData = ref<SysDictType[]>([])
const total = ref(0)
const selectedIds = ref<number[]>([])
const selectedDataIds = ref<number[]>([])

const queryParams = reactive<DictTypeQuery>({ pageNum: 1, pageSize: 20 })

const dialogVisible = ref(false)
const dialogTitle = ref('')
const formRef = ref<FormInstance>()
const form = reactive<any>({ dictId: undefined, dictName: '', dictType: '', status: '0', remark: '' })
const rules: FormRules = {
  dictName: [{ required: true, message: '请输入字典名称', trigger: 'blur' }],
  dictType: [{ required: true, message: '请输入字典类型', trigger: 'blur' }]
}

function errText(e: any, fallback: string) {
  return e?.response?.data?.msg || e?.message || fallback
}
async function loadData() {
  loading.value = true
  loadError.value = ''
  try {
    const res = await getDictTypeList(queryParams)
    if (res.data?.code === 200) {
      const payload = res.data.data
      // Backend returns R<List<SysDictType>>: data is array directly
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
      throw new Error(res.data?.msg || '获取字典列表失败')
    }
  } catch (e: unknown) {
    tableData.value = []
    total.value = 0
    loadError.value = errText(e, '获取字典列表失败')
  }
  finally { loading.value = false }
}

function handleQuery() { queryParams.pageNum = 1; loadData() }
function resetQuery() { Object.assign(queryParams, { pageNum: 1, pageSize: 20 }); loadData() }

function handleAdd() {
  dialogTitle.value = '新增字典'
  Object.assign(form, { dictId: undefined, dictName: '', dictType: '', status: '0', remark: '' })
  dialogVisible.value = true
}

async function handleExportType() {
  try {
    const data = await exportDictType(queryParams)
    downloadBlob(data.data, '字典类型列表.xlsx')
    ElMessage.success('导出成功')
  } catch (e: unknown) {
    ElMessage.error(e instanceof Error ? e.message : '导出失败')
  }
}

async function handleExportData() {
  try {
    const data = await exportDictData(dataParams)
    downloadBlob(data.data, '字典数据列表.xlsx')
    ElMessage.success('导出成功')
  } catch (e: unknown) {
    ElMessage.error(e instanceof Error ? e.message : '导出失败')
  }
}

function handleSelectionChange(rows: SysDictType[]) {
  selectedIds.value = rows.map(r => r.dictId!)
}

async function handleBatchDelete() {
  try {
    await ElMessageBox.confirm(`确认删除选中的 ${selectedIds.value.length} 条记录吗？`, '警告', { type: 'warning' })
  } catch {
    return
  }
  try {
    await deleteDictType(selectedIds.value.join(','))
    ElMessage.success('删除成功')
    loadData()
  } catch (e: unknown) {
    ElMessage.error(errText(e, '删除失败'))
  }
}

function handleDataSelectionChange(rows: SysDictData[]) {
  selectedDataIds.value = rows.map(r => r.dictCode!)
}

async function handleBatchDeleteData() {
  try {
    await ElMessageBox.confirm(`确认删除选中的 ${selectedDataIds.value.length} 条记录吗？`, '警告', { type: 'warning' })
  } catch {
    return
  }
  try {
    await deleteDictData(selectedDataIds.value.join(','))
    ElMessage.success('删除成功')
    loadDictData()
  } catch (e: unknown) {
    ElMessage.error(errText(e, '删除失败'))
  }
}

function handleEdit(row: any) {
  dialogTitle.value = '编辑字典'
  Object.assign(form, { ...row })
  dialogVisible.value = true
}

async function handleSubmit() {
  await formRef.value?.validate()
  try {
    if (form.dictId) { await updateDictType(form) } else { await addDictType(form) }
    ElMessage.success('保存成功')
    dialogVisible.value = false
    loadData()
  } catch (e: unknown) { ElMessage.error(e instanceof Error ? e.message : '保存失败') }
}

async function handleDelete(row: any) {
  try {
    await ElMessageBox.confirm(`确认删除字典「${row.dictName}」吗？`, '警告', { type: 'warning' })
  } catch {
    return
  }
  try {
    await deleteDictType(String(row.dictId))
    ElMessage.success('删除成功')
    loadData()
  } catch (e: unknown) {
    ElMessage.error(errText(e, '删除失败'))
  }
}

async function handleRefreshCache() {
  try {
    await refreshDictCache()
    ElMessage.success('缓存已清理')
  } catch (e: unknown) { ElMessage.error(e instanceof Error ? e.message : '清理失败') }
}

// ========== 字典数据 ==========
const dataDialogVisible = ref(false)
const dataFormVisible = ref(false)
const dataFormTitle = ref('')
const dataFormRef = ref<FormInstance>()
const currentDictType = ref('')
const currentDictId = ref<number>()

const dataParams = reactive<DictDataQuery>({ pageNum: 1, pageSize: 20, dictType: '' })
const dataTable = ref<SysDictData[]>([])
const dataTotal = ref(0)
const dataLoading = ref(false)
const dataError = ref('')
const dataForm = reactive<any>({ dictCode: undefined, dictType: '', dictLabel: '', dictValue: '', dictSort: 0, status: '0', isDefault: 'N', remark: '' })
const dataRules: FormRules = {
  dictLabel: [{ required: true, message: '请输入字典标签', trigger: 'blur' }],
  dictValue: [{ required: true, message: '请输入字典键值', trigger: 'blur' }],
  dictSort: [{ required: true, message: '请输入排序', trigger: 'blur' }]
}

function handleData(row: any) {
  currentDictType.value = row.dictType
  currentDictId.value = row.dictId
  dataParams.dictType = row.dictType
  dataDialogVisible.value = true
  loadDictData()
}

async function loadDictData() {
  dataLoading.value = true
  dataError.value = ''
  try {
    const res = await getDictDataList(dataParams)
    if (res.data?.code === 200) {
      const payload = res.data.data
      // Backend returns R<List<SysDictData>>: data is array directly
      if (Array.isArray(payload)) {
        dataTable.value = payload
        dataTotal.value = payload.length
      } else if (payload?.records) {
        dataTable.value = payload.records || []
        dataTotal.value = payload.total ?? payload.records.length
      } else {
        dataTable.value = []
        dataTotal.value = 0
      }
    } else {
      throw new Error(res.data?.msg || '获取字典数据失败')
    }
  } catch (e: unknown) {
    dataTable.value = []
    dataTotal.value = 0
    dataError.value = errText(e, '获取字典数据失败')
  }
  finally { dataLoading.value = false }
}

function handleAddData() {
  dataFormTitle.value = '新增字典数据'
  Object.assign(dataForm, { dictCode: undefined, dictType: currentDictType.value, dictLabel: '', dictValue: '', dictSort: 0, status: '0', isDefault: 'N', remark: '' })
  dataFormVisible.value = true
}

function handleEditData(row: any) {
  dataFormTitle.value = '编辑字典数据'
  Object.assign(dataForm, { ...row })
  dataFormVisible.value = true
}

async function handleDataSubmit() {
  await dataFormRef.value?.validate()
  try {
    if (dataForm.dictCode) { await updateDictData(dataForm) } else { await addDictData(dataForm) }
    ElMessage.success('保存成功')
    dataFormVisible.value = false
    loadDictData()
  } catch (e: unknown) { ElMessage.error(e instanceof Error ? e.message : '保存失败') }
}

async function handleDeleteData(row: any) {
  try {
    await ElMessageBox.confirm(`确认删除字典数据「${row.dictLabel}」吗？`, '警告', { type: 'warning' })
  } catch {
    return
  }
  try {
    await deleteDictData(String(row.dictCode))
    ElMessage.success('删除成功')
    loadDictData()
  } catch (e: unknown) {
    ElMessage.error(errText(e, '删除失败'))
  }
}

loadData()
</script>

<style scoped>
.page-container { padding: 20px; }
</style>
