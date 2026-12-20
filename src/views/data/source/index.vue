<template>
  <div class="data-source-page">
    <TitleArea title="数据源管理" subtitle="数据源注册、连通性测试与生命周期管理（DataSourceController /data/source/v1）" />

    <el-card shadow="never">
      <div class="filters">
        <el-input v-model="query.sourceName" placeholder="名称" clearable style="width:150px" @keyup.enter="load" />
        <el-select v-model="query.category" placeholder="类别" clearable style="width:130px">
          <el-option label="MARKET" value="MARKET" /><el-option label="MCP" value="MCP" /><el-option label="FILE" value="FILE" />
        </el-select>
        <el-select v-model="query.lifecycleStatus" placeholder="生命周期" clearable style="width:140px">
          <el-option v-for="s in lifecycleOpts" :key="s" :label="s" :value="s" />
        </el-select>
        <el-select v-model="query.enabled" placeholder="启用" clearable style="width:110px">
          <el-option label="启用" :value="1" /><el-option label="停用" :value="0" />
        </el-select>
        <el-button type="primary" :icon="Search" @click="load">查询</el-button>
        <el-button :icon="Refresh" @click="reset">重置</el-button>
        <el-button type="success" :icon="Plus" @click="openCreate">新增数据源</el-button>
        <el-button :icon="Connection" :loading="batching" @click="batchCheck">批量健康检查</el-button>
      </div>

      <StateBlock v-if="loadError" type="error" :title="`数据源列表加载失败：${loadError}`">
        <el-button type="primary" @click="load">重试</el-button>
      </StateBlock>
      <template v-else>
      <DataTable :data="list" :loading="loading" stripe @refresh="load">
        <el-table-column prop="sourceCode" label="编码" min-width="160" />
        <el-table-column prop="sourceName" label="名称" min-width="160" />
        <el-table-column prop="category" label="类别" width="100" />
        <el-table-column prop="transport" label="传输" width="100" />
        <el-table-column prop="endpoint" label="端点" min-width="200" show-overflow-tooltip />
        <el-table-column prop="lifecycleStatus" label="生命周期" width="120">
          <template #default="{ row }"><el-tag size="small">{{ row.lifecycleStatus || '-' }}</el-tag></template>
        </el-table-column>
        <el-table-column prop="healthStatus" label="健康" width="100">
          <template #default="{ row }"><el-tag :type="row.healthStatus === 'UP' ? 'success' : row.healthStatus === 'DOWN' ? 'danger' : 'info'" size="small">{{ row.healthStatus || '-' }}</el-tag></template>
        </el-table-column>
        <el-table-column prop="enabled" label="启用" width="80">
          <template #default="{ row }"><el-tag :type="row.enabled === 1 ? 'success' : 'info'" size="small">{{ row.enabled === 1 ? '是' : '否' }}</el-tag></template>
        </el-table-column>
        <el-table-column prop="lastCheckTime" label="最近检测" width="180" />
        <el-table-column label="操作" width="260" align="center" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" size="small" @click="openEdit(row)">编辑</el-button>
            <el-button link type="success" size="small" @click="testConn(row)">连通测试</el-button>
            <el-button link type="warning" size="small" @click="openTransition(row)">流转</el-button>
            <el-popconfirm title="确认删除？" @confirm="remove(row)">
              <template #reference><el-button link type="danger" size="small">删除</el-button></template>
            </el-popconfirm>
          </template>
        </el-table-column>
      </DataTable>
      <pagination-bar v-model:current-page="query.pageNum" v-model:page-size="query.pageSize" :total="total" @change="load" />
      </template>
    </el-card>

    <el-dialog v-model="dialogVisible" :title="editing ? '编辑数据源' : '新增数据源'" width="620px" append-to-body>
      <el-form :model="form" label-width="110px">
        <el-form-item label="编码" required>
          <el-input v-model="form.sourceCode" :disabled="editing" placeholder="小写字母/数字/下划线，≤64" />
        </el-form-item>
        <el-form-item label="名称" required><el-input v-model="form.sourceName" /></el-form-item>
        <el-form-item label="类别" required>
          <el-select v-model="form.category" style="width:100%">
            <el-option label="MARKET" value="MARKET" /><el-option label="MCP" value="MCP" /><el-option label="FILE" value="FILE" />
          </el-select>
        </el-form-item>
        <el-form-item label="子类型">
          <el-select v-model="form.subType" placeholder="请选择子类型" clearable style="width:100%">
            <el-option v-for="opt in subTypeOptions" :key="opt.value" :label="opt.label" :value="opt.value" />
          </el-select>
        </el-form-item>
        <el-form-item label="传输方式" required>
          <el-select v-model="form.transport" style="width:100%">
            <el-option v-for="t in transportOpts" :key="t" :label="t" :value="t" />
          </el-select>
        </el-form-item>
        <el-form-item label="实现类"><el-input v-model="form.implClass" /></el-form-item>
        <el-form-item label="端点" required><el-input v-model="form.endpoint" placeholder="≤512" /></el-form-item>
        <el-form-item label="鉴权方式">
          <el-select v-model="form.authType" style="width:100%">
            <el-option v-for="a in authOpts" :key="a" :label="a" :value="a" />
          </el-select>
        </el-form-item>
        <el-form-item label="鉴权值"><el-input v-model="form.authValue" type="password" show-password placeholder="明文，服务端加密" /></el-form-item>
        <el-form-item label="分级">
          <el-select v-model="form.tier" placeholder="请选择分级" clearable style="width:100%">
            <el-option v-for="opt in tierOptions" :key="opt.value" :label="opt.label" :value="opt.value" />
          </el-select>
        </el-form-item>
        <el-form-item label="限流"><el-input v-model="form.rateLimit" /></el-form-item>
        <el-form-item label="优先级"><el-input-number v-model="form.priority" :min="0" /></el-form-item>
        <el-form-item label="MCP ServerID"><el-input v-model.number="form.mcpServerId" type="number" /></el-form-item>
        <el-form-item label="启用"><el-switch v-model="form.enabled" :active-value="1" :inactive-value="0" /></el-form-item>
        <el-form-item label="场景标签"><el-input v-model="form.sceneTags" placeholder="逗号分隔" /></el-form-item>
        <el-form-item label="配置JSON"><el-input v-model="form.configJson" type="textarea" :rows="2" /></el-form-item>
        <el-form-item label="备注"><el-input v-model="form.remark" type="textarea" :rows="2" /></el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible=false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="save">保存</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="transVisible" title="生命周期流转" width="460px" append-to-body>
      <el-form label-width="90px">
        <el-form-item label="目标状态">
          <el-select v-model="transForm.targetStatus" style="width:100%">
            <el-option v-for="s in lifecycleOpts" :key="s" :label="s" :value="s" />
          </el-select>
        </el-form-item>
        <el-form-item label="原因"><el-input v-model="transForm.reason" type="textarea" :rows="2" /></el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="transVisible=false">取消</el-button>
        <el-button type="primary" :loading="transSaving" @click="doTransition">确认流转</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="testVisible" title="连通性测试结果" width="460px" append-to-body>
      <el-descriptions :column="1" border v-if="testResult">
        <el-descriptions-item label="成功"><el-tag :type="testResult.success ? 'success' : 'danger'">{{ testResult.success ? '成功' : '失败' }}</el-tag></el-descriptions-item>
        <el-descriptions-item label="延迟">{{ testResult.latencyMs }} ms</el-descriptions-item>
        <el-descriptions-item label="错误信息">{{ testResult.errorMessage || '-' }}</el-descriptions-item>
      </el-descriptions>
      <span v-else>测试中…</span>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, computed, onMounted } from 'vue'
import { Search, Refresh, Plus, Connection } from '@element-plus/icons-vue'
import ElMessage from 'element-plus/es/components/message/index'
import {
  dataSourcePage, createDataSource, updateDataSource, deleteDataSource,
  testDataSourceByCode, transitionDataSource, batchHealthCheck
} from '@/api/modules/data'
import TitleArea from '@/components/business/TitleArea.vue'
import DataTable from '@/components/business/DataTable.vue'
import PaginationBar from '@/components/business/PaginationBar.vue'
import StateBlock from '@/components/common/StateBlock.vue'

defineOptions({ name: 'DataSourceIndex' })

function errText(e: any, fallback: string): string {
  return e?.response?.data?.msg || e?.message || fallback
}

const lifecycleOpts = ['DRAFT', 'TESTING', 'ACTIVE', 'DEGRADED', 'RETIRED', 'REJECTED']
const transportOpts = ['STDIO', 'SSE', 'HTTP', 'JDBC', 'REST', 'WS']
const authOpts = ['NONE', 'API_KEY', 'TOKEN', 'BEARER_TOKEN', 'CERT', 'TERMINAL']
const tierOptions = [{ label: '免费', value: 'free' }, { label: '专业版', value: 'pro' }, { label: '旗舰版', value: 'ultimate' }]
const subTypeOptionsMap: Record<string, { label: string; value: string }[]> = {
  MARKET: [{ label: 'Tushare', value: 'tushare' }, { label: 'AKShare', value: 'akshare' }, { label: '福耀', value: 'fuyao' }],
  MCP: [{ label: 'Tushare', value: 'tushare' }, { label: 'AKShare', value: 'akshare' }, { label: '福耀', value: 'fuyao' }],
  FILE: [{ label: 'CSV', value: 'csv' }, { label: 'Excel', value: 'excel' }, { label: 'JSON', value: 'json' }]
}
const subTypeOptions = computed(() => subTypeOptionsMap[form.category] || [])

const loading = ref(false)
const loadError = ref('')
const list = ref<any[]>([])
const total = ref(0)
const query = reactive({ pageNum: 1, pageSize: 15, sourceName: '', category: '', lifecycleStatus: '', enabled: '' as number | string })

const dialogVisible = ref(false)
const editing = ref(false)
const saving = ref(false)
const form = reactive<any>({
  sourceCode: '', sourceName: '', category: 'MARKET', subType: '', transport: 'HTTP', implClass: '',
  endpoint: '', authType: 'NONE', authValue: '', tier: '', rateLimit: '', priority: 0,
  mcpServerId: undefined, enabled: 1, sceneTags: '', configJson: '', remark: ''
})

const transVisible = ref(false)
const transSaving = ref(false)
const transForm = reactive<{ targetStatus: string; reason: string }>({ targetStatus: '', reason: '' })
const transCode = ref('')

const testVisible = ref(false)
const testResult = ref<any>(null)

const batching = ref(false)

async function load() {
  loading.value = true
  loadError.value = ''
  try {
    const r = await dataSourcePage({
      pageNum: query.pageNum, pageSize: query.pageSize,
      sourceName: query.sourceName || undefined,
      category: query.category || undefined,
      lifecycleStatus: query.lifecycleStatus || undefined,
      enabled: query.enabled === '' ? undefined : Number(query.enabled)
    })
    const d = (r as any)?.data?.data
    list.value = d?.records || []
    total.value = d?.total ?? list.value.length
  } catch (e) {
    list.value = []
    total.value = 0
    loadError.value = errText(e, '数据源列表加载失败')
  } finally { loading.value = false }
}
function reset() { query.sourceName = ''; query.category = ''; query.lifecycleStatus = ''; query.enabled = ''; load() }

function openCreate() {
  editing.value = false
  Object.assign(form, {
    sourceCode: '', sourceName: '', category: 'MARKET', subType: '', transport: 'HTTP', implClass: '',
    endpoint: '', authType: 'NONE', authValue: '', tier: '', rateLimit: '', priority: 0,
    mcpServerId: undefined, enabled: 1, sceneTags: '', configJson: '', remark: ''
  })
  dialogVisible.value = true
}
function openEdit(row: any) {
  editing.value = true
  Object.assign(form, { ...row, authValue: '' })
  dialogVisible.value = true
}
async function save() {
  if (!form.sourceCode || !form.sourceName || !form.endpoint) { ElMessage.warning('请填写编码/名称/端点'); return }
  saving.value = true
  try {
    if (editing.value) {
      const { sourceCode, ...body } = form
      await updateDataSource(sourceCode, body)
    } else {
      await createDataSource({ ...form })
    }
    ElMessage.success('已保存'); dialogVisible.value = false; await load()
  } catch (e) {
    ElMessage.error(errText(e, '保存失败'))
  } finally { saving.value = false }
}
async function remove(row: any) {
  try { await deleteDataSource(row.sourceCode); ElMessage.success('已删除'); await load() } catch (e) { ElMessage.error(errText(e, '删除失败')) }
}
async function testConn(row: any) {
  testResult.value = null
  testVisible.value = true
  try {
    const r = await testDataSourceByCode(row.sourceCode)
    testResult.value = (r as any)?.data?.data || {}
  } catch (e: any) {
    testResult.value = { success: false, latencyMs: 0, errorMessage: e?.message || '请求失败' }
  }
}
function openTransition(row: any) {
  transCode.value = row.sourceCode
  transForm.targetStatus = ''
  transForm.reason = ''
  transVisible.value = true
}
async function doTransition() {
  if (!transForm.targetStatus) { ElMessage.warning('请选择目标状态'); return }
  transSaving.value = true
  try {
    await transitionDataSource(transCode.value, { targetStatus: transForm.targetStatus, reason: transForm.reason || undefined })
    ElMessage.success('已流转'); transVisible.value = false; await load()
  } catch (e) {
    ElMessage.error(errText(e, '流转失败'))
  } finally { transSaving.value = false }
}
async function batchCheck() {
  const codes = list.value.map((s) => s.sourceCode).filter(Boolean)
  if (!codes.length) { ElMessage.warning('暂无数据源'); return }
  batching.value = true
  try {
    await batchHealthCheck(codes)
    ElMessage.success('已提交批量健康检查'); setTimeout(load, 800)
  } catch (e) {
    ElMessage.error(errText(e, '批量健康检查失败'))
  } finally { batching.value = false }
}

onMounted(load)
</script>

<style scoped>
.data-source-page { padding: 20px; }
.filters { display: flex; gap: 12px; margin-bottom: 16px; flex-wrap: wrap; align-items: center; }
</style>
