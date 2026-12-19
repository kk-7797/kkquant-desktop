<template>
  <div class="online-page">
    <TitleArea title="在线用户" subtitle="实时查看在线会话，并可强制下线" />

    <div class="summary-grid">
      <StatCard label="当前在线" :value="onlineCount" unit="人" :decimals="0" />
      <StatCard label="本页会话" :value="list.length" unit="条" :decimals="0" />
      <StatCard label="覆盖 IP" :value="uniqueIpCount" unit="个" :decimals="0" />
    </div>

    <el-card shadow="never">
      <template #header>
        <div class="card-head">
          <span>在线会话</span>
          <div class="head-actions">
            <el-input v-model="filter.username" placeholder="用户名" clearable size="small" style="width: 140px" @keyup.enter="load" />
            <el-input v-model="filter.ipaddr" placeholder="IP" clearable size="small" style="width: 140px" @keyup.enter="load" />
            <el-button size="small" type="primary" :icon="Search" @click="load">查询</el-button>
            <el-button size="small" :icon="Refresh" @click="load">刷新</el-button>
          </div>
        </div>
      </template>
      <DataTable :data="list" :loading="loading" stripe @refresh="load">
        <el-table-column prop="userName" label="用户名" width="160" />
        <el-table-column prop="ipaddr" label="IP 地址" width="150" />
        <el-table-column prop="loginLocation" label="登录地点" width="160" show-overflow-tooltip />
        <el-table-column prop="browser" label="浏览器" width="120" />
        <el-table-column prop="os" label="操作系统" width="130" />
        <el-table-column prop="loginTime" label="登录时间" width="180" />
        <el-table-column label="操作" width="120" align="center" fixed="right">
          <template #default="{ row }">
            <el-popconfirm title="确认强制该用户下线？" @confirm="kick(row)">
              <template #reference>
                <el-button link type="danger" size="small">强制下线</el-button>
              </template>
            </el-popconfirm>
          </template>
        </el-table-column>
      </DataTable>
    </el-card>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, computed, onMounted } from 'vue'
import { Search, Refresh } from '@element-plus/icons-vue'
import ElMessage from 'element-plus/es/components/message/index'
import { listOnline, forceLogout, countOnline } from '@/api/modules/monitor'
import TitleArea from '@/components/business/TitleArea.vue'
import DataTable from '@/components/business/DataTable.vue'
import StatCard from '@/components/business/StatCard.vue'

defineOptions({ name: 'MonitorOnline' })

const loading = ref(false)
const list = ref<any[]>([])
const onlineCount = ref(0)
const filter = reactive({ username: '', ipaddr: '' })
const uniqueIpCount = computed(() => new Set(list.value.map((row) => row?.ipaddr).filter(Boolean)).size)

async function load() {
  loading.value = true
  try {
    const [listRes, countRes] = await Promise.all([
      listOnline({ username: filter.username || undefined, ipaddr: filter.ipaddr || undefined, pageNum: 1, pageSize: 100 }),
      countOnline()
    ])
    list.value = (listRes as any)?.data?.data || []
    const c = (countRes as any)?.data?.data
    onlineCount.value = typeof c === 'number' ? c : (c?.count ?? list.value.length)
  } finally { loading.value = false }
}
async function kick(row: any) {
  try {
    await forceLogout(row.tokenId || row.userName)
    ElMessage.success('已强制下线')
    await load()
  } catch { /* ignore */ }
}

onMounted(load)
</script>

<style scoped>
.online-page { padding: 20px; }
.summary-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: var(--kk-spacing-md); margin-bottom: var(--kk-spacing-md); }
@media (max-width: 1100px) { .summary-grid { grid-template-columns: 1fr; } }
.card-head { display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 8px; }
.head-actions { display: flex; gap: 8px; }
</style>
