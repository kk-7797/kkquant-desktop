<template>
  <div class="page-container">
    <TitleArea title="Prometheus 监控" description="Spring Boot Actuator 暴露的 Prometheus 指标（原始 exposition 格式）" :loading="loading" show-refresh @refresh="load">
      <template #extra>
        <el-switch v-model="autoRefresh" active-text="自动刷新(10s)" @change="toggleAuto" />
      </template>
    </TitleArea>

    <el-card shadow="never" class="section-card">
      <template #header>
        <div class="card-head">
          <span>GET /actuator/prometheus</span>
          <el-tag size="small" type="info">{{ lineCount }} 行</el-tag>
        </div>
      </template>
      <StateBlock v-if="loadError" type="error" :title="`Prometheus 指标加载失败：${loadError}`">
        <el-button type="primary" @click="load">重试</el-button>
      </StateBlock>
      <pre v-else class="metrics" v-loading="loading">{{ metrics }}</pre>
    </el-card>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted, onUnmounted } from 'vue'
import { ElMessage } from 'element-plus'
import TitleArea from '@/components/business/TitleArea.vue'
import StateBlock from '@/components/common/StateBlock.vue'
import request from '@/api/base'

const loading = ref(false)
const loadError = ref('')
const metrics = ref('')
const autoRefresh = ref(false)
let timer: number | undefined

const lineCount = computed(() => (metrics.value ? metrics.value.split('\n').filter(Boolean).length : 0))

async function load() {
  loading.value = true
  loadError.value = ''
  try {
    const res: any = await request.get('/actuator/prometheus', { responseType: 'text' })
    metrics.value = typeof res?.data === 'string' ? res.data : String(res?.data ?? '')
  } catch (e: any) {
    loadError.value = e?.response?.data?.msg || e?.message || '指标拉取失败'
    ElMessage.error(loadError.value)
  } finally {
    loading.value = false
  }
}

function toggleAuto(val: boolean | string | number) {
  if (val) {
    timer = window.setInterval(load, 10_000)
  } else if (timer) {
    clearInterval(timer)
    timer = undefined
  }
}

onMounted(load)
onUnmounted(() => timer && clearInterval(timer))
</script>

<style scoped lang="scss">
.section-card {
  border-radius: var(--kk-radius-sm);
}
.card-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
}
.metrics {
  margin: 0;
  max-height: 60vh;
  overflow: auto;
  font-size: var(--kk-font-size-sm);
  line-height: 1.5;
  white-space: pre;
  word-break: normal;
  font-family: var(--el-font-family-mono, monospace);
}
</style>
