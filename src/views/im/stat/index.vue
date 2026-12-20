<template>
  <div class="page-container">
    <TitleArea title="IM 数据统计" description="即时通讯在线、会话、消息与违规概览" :loading="loading" show-refresh @refresh="load" />

    <StateBlock v-if="loadError" type="error" :title="`IM 统计加载失败：${loadError}`">
      <el-button type="primary" @click="load">重试</el-button>
    </StateBlock>
    <template v-else>
    <el-row :gutter="16" class="stat-row">
      <el-col :span="6" v-for="s in stats" :key="s.label">
        <el-card shadow="hover" class="stat-card">
          <div class="stat-label">{{ s.label }}</div>
          <div class="stat-value" :style="{ color: s.color }">{{ s.value }}</div>
          <div class="stat-sub">{{ s.sub }}</div>
        </el-card>
      </el-col>
    </el-row>

    <el-card shadow="never" class="section-card">
      <template #header>说明</template>
      <ul class="notes">
        <li>在线用户数：当前连接到 IM 服务的用户总数。</li>
        <li>总会话数：系统内累计创建的会话数量。</li>
        <li>今日消息量：当日产生的消息条数。</li>
        <li>违规消息数：被风控/审核标记为违规的消息数。</li>
      </ul>
    </el-card>
    </template>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted } from 'vue'
import TitleArea from '@/components/business/TitleArea.vue'
import StateBlock from '@/components/common/StateBlock.vue'
import { getImStatsOverview } from '@/api/modules/im'

const loading = ref(false)
const loadError = ref('')
const data = ref<any>(null)

const stats = computed(() => {
  const d = data.value || {}
  return [
    { label: '在线用户数', value: d.onlineCount ?? '-', sub: '当前在线', color: 'var(--el-color-success)' },
    { label: '总会话数', value: d.totalConversations ?? '-', sub: '累计会话', color: 'var(--el-color-primary)' },
    { label: '今日消息量', value: d.todayMessages ?? '-', sub: '当日消息', color: 'var(--el-color-warning)' },
    { label: '违规消息数', value: d.violationCount ?? '-', sub: '风控标记', color: 'var(--el-color-danger)' }
  ]
})

async function load() {
  loading.value = true
  loadError.value = ''
  try {
    const res: any = await getImStatsOverview()
    data.value = res?.data?.data ?? {}
  } catch (e: any) {
    data.value = null
    loadError.value = e?.response?.data?.msg || e?.message || '统计加载失败'
  } finally {
    loading.value = false
  }
}

onMounted(load)
</script>

<style scoped lang="scss">
.stat-row {
  margin-bottom: 16px;
}
.stat-card {
  border-radius: var(--kk-radius-sm);
  text-align: center;
}
.stat-label {
  font-size: var(--kk-font-size-body);
  color: var(--el-text-color-regular);
}
.stat-value {
  font-size: var(--kk-font-size-display-sm);
  font-weight: 700;
  margin: 6px 0;
}
.stat-sub {
  font-size: var(--kk-font-size-sm);
  color: var(--el-text-color-secondary);
}
.section-card {
  border-radius: var(--kk-radius-sm);
}
.notes {
  margin: 0;
  padding-left: 18px;
  color: var(--el-text-color-secondary);
  font-size: var(--kk-font-size-body);
  line-height: 1.8;
}
</style>
