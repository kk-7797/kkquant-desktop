<template>
  <div class="relay-page">
    <TitleArea title="中继配置状态" subtitle="Java 侧中继 Key/Device 来源、自动同步开关与管面健康探测（脱敏，不含密钥明文）" />

    <el-card shadow="never" v-loading="loading">
      <template #header>
        <div class="card-head">
          <span>链路准备度</span>
          <el-button size="small" :icon="Refresh" @click="load">刷新</el-button>
        </div>
      </template>

      <el-alert v-if="error" type="warning" :closable="false" :title="String(error)" />

      <template v-if="data">
        <el-row :gutter="16">
          <el-col :span="6" v-for="item in lights" :key="item.label">
            <el-card shadow="hover" class="light-card">
              <div class="light-label">{{ item.label }}</div>
              <el-tag :type="item.ok ? 'success' : 'danger'" effect="dark" size="large">{{ item.ok ? '正常' : '异常' }}</el-tag>
              <div class="light-sub">{{ item.sub }}</div>
            </el-card>
          </el-col>
        </el-row>

        <el-descriptions :column="2" border style="margin-top:16px">
          <el-descriptions-item label="API Key 来源">{{ data.apiKeySource }}</el-descriptions-item>
          <el-descriptions-item label="Device 来源">{{ data.deviceIdSource }}</el-descriptions-item>
          <el-descriptions-item label="Device(脱敏)">{{ data.deviceIdMasked || '-' }}</el-descriptions-item>
          <el-descriptions-item label="自动同步">{{ data.autoSyncEnabled ? '开启' : '关闭' }}</el-descriptions-item>
          <el-descriptions-item label="管面可达">{{ data.adminReachable ? '是' : '否' }}</el-descriptions-item>
          <el-descriptions-item label="管面延迟">{{ data.adminLatencyMs }} ms</el-descriptions-item>
          <el-descriptions-item label="已连接设备数">{{ data.devicesConnected }}</el-descriptions-item>
          <el-descriptions-item label="WebSocket 连接">{{ data.wsConnections }}</el-descriptions-item>
          <el-descriptions-item label="最后热加载">{{ data.lastReloadAt }}</el-descriptions-item>
          <el-descriptions-item label="热加载次数">{{ data.reloadCount }}</el-descriptions-item>
          <el-descriptions-item label="探测消息" :span="2">{{ data.message }}</el-descriptions-item>
        </el-descriptions>
      </template>
    </el-card>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { Refresh } from '@element-plus/icons-vue'
import { getRelayConfigStatus } from '@/api/modules/test'
import TitleArea from '@/components/business/TitleArea.vue'

defineOptions({ name: 'RelayConfig' })

const loading = ref(false)
const error = ref<any>(null)
const data = ref<any>(null)

const lights = ref<any[]>([])

function buildLights(d: any) {
  lights.value = [
    { label: 'API Key', ok: !!d.apiKeyConfigured, sub: d.apiKeySource },
    { label: 'Device', ok: !!d.deviceIdConfigured, sub: d.deviceIdSource },
    { label: '管面可达', ok: !!d.adminReachable, sub: d.adminLatencyMs + 'ms' },
    { label: '自动同步', ok: !!d.autoSyncEnabled, sub: d.autoSyncEnabled ? 'ON' : 'OFF' }
  ]
}

async function load() {
  loading.value = true
  error.value = null
  try { const r = await getRelayConfigStatus(); data.value = (r as any)?.data?.data || null; if (data.value) buildLights(data.value) } catch (e: any) { error.value = e?.message || '获取失败' } finally { loading.value = false }
}
onMounted(load)
</script>

<style scoped>
.relay-page { padding: 20px; }
.card-head { display: flex; justify-content: space-between; align-items: center; }
.light-card { text-align: center; }
.light-label { font-size: var(--kk-font-size-body); color: var(--el-text-color-regular); margin-bottom: 8px; }
.light-sub { font-size: var(--kk-font-size-sm); color: var(--el-text-color-secondary); margin-top: 8px; }
</style>
