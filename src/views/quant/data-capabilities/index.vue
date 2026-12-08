<template>
  <div class="dal-page">
    <TitleArea
      title="数据能力"
      subtitle="KKDate 数据接入层：采集区取数 → core 库存 → 内网只读。此处只列目录，不触发抓取"
    />

    <div class="toolbar">
      <el-tag v-if="version" type="info">core {{ version }}</el-tag>
      <el-tag type="success">{{ datasets.length }} 个数据集</el-tag>
      <el-button :icon="Refresh" :loading="loading" @click="load">刷新</el-button>
    </div>

    <el-alert
      v-if="degraded"
      type="warning"
      :closable="false"
      show-icon
      :title="reason || '数据接入层不可用'"
      class="notice"
    />

    <el-card shadow="never">
      <el-table v-loading="loading" :data="datasets" size="small" max-height="560">
        <el-table-column prop="datasetId" label="数据集" min-width="170" show-overflow-tooltip />
        <el-table-column prop="schemaVersion" label="schema" width="90" align="center" />
        <el-table-column prop="partition" label="分区" width="110" align="center" />
        <el-table-column prop="partitionFormat" label="分区格式" min-width="130" show-overflow-tooltip />
        <el-table-column prop="cadence" label="更新频率" width="100" align="center" />
        <el-table-column prop="writeMode" label="写入模式" min-width="140" align="center" />
        <el-table-column prop="retention" label="保留期" min-width="160" show-overflow-tooltip />
        <el-table-column prop="owner" label="归属" width="100" align="center" />
        <el-table-column prop="license" label="许可" min-width="180" show-overflow-tooltip />
      </el-table>
    </el-card>
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'
import ElMessage from 'element-plus/es/components/message/index'
import { Refresh } from '@element-plus/icons-vue'
import TitleArea from '@/components/business/TitleArea.vue'
import { getDalDatasets, type DalDatasetItem } from '@/api/modules/quant-data'

const datasets = ref<DalDatasetItem[]>([])
const version = ref<string | null>(null)
const degraded = ref(false)
const reason = ref<string | null>(null)
const loading = ref(false)

async function load() {
  loading.value = true
  try {
    const res = await getDalDatasets()
    datasets.value = res.datasets || []
    version.value = res.version || null
    degraded.value = Boolean(res.degraded)
    reason.value = res.reason || null
  } catch (e) {
    degraded.value = true
    reason.value = (e as Error)?.message || '数据接入层不可用'
    datasets.value = []
    ElMessage.error(reason.value)
  } finally {
    loading.value = false
  }
}

onMounted(load)
</script>

<style scoped>
.dal-page {
  padding: 16px;
}
.toolbar {
  display: flex;
  gap: 8px;
  align-items: center;
  margin-bottom: 12px;
}
.notice {
  margin-bottom: 12px;
}
</style>
