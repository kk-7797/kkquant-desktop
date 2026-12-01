<template>
  <div class="sim-position-page">
    <TitleArea title="模拟持仓" subtitle="查询模拟交易实例的当前持仓" />

    <el-alert
      v-if="loadError"
      class="sim-load-error"
      type="error"
      :closable="false"
      show-icon
      :title="`持仓加载失败：${loadError}`"
    >
      <el-button link type="primary" @click="load">重试</el-button>
    </el-alert>

    <div class="toolbar">
      <el-input v-model="instanceId" placeholder="实例ID" clearable style="width: 240px" @keyup.enter="load" />
      <el-button type="primary" :icon="Search" @click="load">查询</el-button>
    </div>

    <el-card shadow="never" v-loading="loading">
      <template #header><span>持仓列表</span></template>
      <el-empty v-if="!list.length" description="暂无持仓数据" />
      <el-table v-else :data="list" stripe>
        <el-table-column prop="id" label="ID" width="80" />
        <el-table-column prop="instanceId" label="实例ID" width="220" show-overflow-tooltip />
        <el-table-column prop="symbol" label="标的" width="120" />
        <el-table-column prop="quantity" label="数量" width="120" align="right" />
        <el-table-column prop="costPrice" label="成本价" width="120" align="right" />
        <el-table-column prop="openedAt" label="开仓时间" width="180" />
        <el-table-column prop="lastAddedAt" label="最近加仓" width="180" />
        <el-table-column prop="openSignalCode" label="开仓信号" min-width="160" show-overflow-tooltip />
      </el-table>
    </el-card>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { Search } from '@element-plus/icons-vue'
import { queryPositions } from '@/api/modules/quant-sim-trading'
import TitleArea from '@/components/business/TitleArea.vue'

defineOptions({ name: 'QuantSimPosition' })

const loading = ref(false)
const loadError = ref('')
const list = ref<any[]>([])
const instanceId = ref('')

async function load() {
  loading.value = true
  loadError.value = ''
  try {
    const res = await queryPositions(instanceId.value || undefined)
    list.value = (res as any)?.data?.data || []
  } catch (e) {
    list.value = []
    loadError.value = (e as Error).message || '未知错误'
  } finally { loading.value = false }
}

onMounted(() => { load() })
</script>

<style scoped>
.sim-position-page { padding: 20px; }
.sim-load-error { margin-bottom: 12px; }
.toolbar { display: flex; gap: 12px; margin-bottom: 16px; }
</style>
