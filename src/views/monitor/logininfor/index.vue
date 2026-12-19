<template>
  <div class="logininfor-page">
    <TitleArea title="登录日志" subtitle="登录行为审计：成功/失败、IP、地理位置与终端" />

    <!-- 汇总卡：总数取接口 total，成功/失败/IP 数按当前页实时聚合 -->
    <div class="summary-grid">
      <StatCard label="日志总数" :value="total" unit="条" :decimals="0" />
      <StatCard label="本页成功" :value="pageSuccess" unit="条" status="success" :decimals="0" />
      <StatCard label="本页失败" :value="pageFail" unit="条" :status="pageFail ? 'danger' : 'neutral'" :decimals="0" />
      <StatCard label="覆盖 IP" :value="uniqueIpCount" unit="个" :decimals="0" />
    </div>

    <el-card shadow="never">
      <template #header>
        <div class="card-head">
          <span>登录日志</span>
          <div class="head-actions">
            <el-button size="small" :icon="Delete" type="danger" plain :disabled="!selection.length" @click="batchDelete">删除</el-button>
            <el-button size="small" :icon="Delete" plain @click="clean">清空</el-button>
          </div>
        </div>
      </template>

      <div class="filters">
        <el-input v-model="query.loginName" placeholder="登录名" clearable style="width: 140px" @keyup.enter="load" />
        <el-select v-model="query.status" placeholder="状态" clearable style="width: 120px" @change="load">
          <el-option label="成功" value="0" />
          <el-option label="失败" value="1" />
        </el-select>
        <el-input v-model="query.ipaddr" placeholder="IP 地址" clearable style="width: 150px" @keyup.enter="load" />
        <el-date-picker v-model="dateRange" type="daterange" value-format="YYYY-MM-DD" range-separator="~" start-placeholder="开始" end-placeholder="结束" style="width: 260px" />
        <el-button type="primary" :icon="Search" @click="load">查询</el-button>
        <el-button :icon="Refresh" @click="reset">重置</el-button>
      </div>

      <StateBlock v-if="loadError" type="error" :title="`登录日志加载失败：${loadError}`">
        <el-button type="primary" @click="load">重试</el-button>
      </StateBlock>
      <DataTable v-else :data="list" :loading="loading" stripe @refresh="load" @selection-change="(rows:any[]) => selection = rows">
        <el-table-column type="selection" width="45" />
        <el-table-column prop="infoId" label="ID" width="80" />
        <el-table-column prop="loginName" label="登录名" width="140" />
        <el-table-column prop="ipaddr" label="IP 地址" width="140" />
        <el-table-column prop="loginLocation" label="登录地点" width="150" show-overflow-tooltip />
        <el-table-column prop="browser" label="浏览器" width="110" />
        <el-table-column prop="os" label="操作系统" width="120" />
        <el-table-column prop="status" label="状态" width="90" align="center">
          <template #default="{ row }">
            <el-tag :type="row.status === '0' ? 'success' : 'danger'" size="small">{{ row.status === '0' ? '成功' : '失败' }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="msg" label="提示" min-width="160" show-overflow-tooltip />
        <el-table-column prop="loginTime" label="登录时间" width="180" />
      </DataTable>
      <pagination-bar v-model:current-page="query.pageNum" v-model:page-size="query.pageSize" :total="total" @change="load" />
    </el-card>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, computed, onMounted } from 'vue'
import { Search, Refresh, Delete } from '@element-plus/icons-vue'
import ElMessage from 'element-plus/es/components/message/index'
import { ElMessageBox } from 'element-plus'
import { listLogininfor, deleteLogininfor, cleanLogininfor } from '@/api/modules/monitor'
import TitleArea from '@/components/business/TitleArea.vue'
import StateBlock from '@/components/common/StateBlock.vue'
import DataTable from '@/components/business/DataTable.vue'
import PaginationBar from '@/components/business/PaginationBar.vue'
import StatCard from '@/components/business/StatCard.vue'

defineOptions({ name: 'MonitorLogininfor' })

const loading = ref(false)
const loadError = ref('')
const list = ref<any[]>([])
const total = ref(0)
const selection = ref<any[]>([])
const dateRange = ref<[string, string] | null>(null)
const query = reactive({ pageNum: 1, pageSize: 15, loginName: '', status: '', ipaddr: '' })
const pageSuccess = computed(() => list.value.filter((r) => String(r?.status) === '0').length)
const pageFail = computed(() => list.value.filter((r) => String(r?.status) !== '0').length)
const uniqueIpCount = computed(() => new Set(list.value.map((r) => r?.ipaddr).filter(Boolean)).size)

function errTextOf(e: unknown, fallback: string): string {
  if (e instanceof Error && e.message) return e.message
  if (typeof e === 'string' && e) return e
  return fallback
}

async function load() {
  loading.value = true
  loadError.value = ''
  try {
    const res = await listLogininfor({
      pageNum: query.pageNum, pageSize: query.pageSize,
      loginName: query.loginName || undefined, status: query.status || undefined, ipaddr: query.ipaddr || undefined,
      beginTime: dateRange.value?.[0], endTime: dateRange.value?.[1]
    })
    const data = (res as any)?.data?.data
    list.value = data?.records || []
    total.value = data?.total ?? list.value.length
  } catch (e) {
    list.value = []
    total.value = 0
    selection.value = []
    loadError.value = errTextOf(e, '未知错误')
    ElMessage.error('登录日志加载失败：' + loadError.value)
  } finally { loading.value = false }
}
function reset() {
  query.loginName = ''; query.status = ''; query.ipaddr = ''; dateRange.value = null
  load()
}
async function batchDelete() {
  const ids = selection.value.map((r) => r.infoId).join(',')
  try {
    await ElMessageBox.confirm(`确认删除选中的 ${selection.value.length} 条记录？`, '提示', { type: 'warning' })
    await deleteLogininfor(ids)
    ElMessage.success('删除成功')
    await load()
  } catch { /* cancel */ }
}
async function clean() {
  try {
    await ElMessageBox.confirm('确认清空全部登录日志？', '提示', { type: 'warning' })
    await cleanLogininfor()
    ElMessage.success('已清空')
    await load()
  } catch { /* cancel */ }
}

onMounted(load)
</script>

<style scoped>
.logininfor-page { padding: 20px; }
.summary-grid { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: var(--kk-spacing-md); margin-bottom: var(--kk-spacing-md); }
@media (max-width: 1100px) { .summary-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
.card-head { display: flex; justify-content: space-between; align-items: center; }
.head-actions { display: flex; gap: 8px; }
.filters { display: flex; gap: 12px; margin-bottom: 16px; flex-wrap: wrap; align-items: center; }
</style>
