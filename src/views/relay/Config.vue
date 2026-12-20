<template>
  <div class="page-container">
    <TitleArea title="配置管理" description="当前租户/用户的中继连接配置快照（脱敏，不含密钥明文）" :loading="loading" show-refresh @refresh="load" />

    <el-alert type="info" :closable="false" show-icon class="mb-16">
      以下为只读快照，由 kk-quant 从 sys_config 与启动参数聚合。修改中继 API Key / Device 请在对应页面操作并「推送」热生效。
    </el-alert>

    <StateBlock v-if="loadError" type="error" :title="`配置加载失败：${loadError}`">
      <el-button type="primary" @click="load">重试</el-button>
    </StateBlock>

    <template v-else>
    <el-card shadow="never" v-loading="loading" class="section-card">
      <template #header><span>链路准备度</span></template>
      <el-row :gutter="16">
        <el-col :span="6" v-for="l in lights" :key="l.label">
          <el-card shadow="hover" class="light-card">
            <div class="light-label">{{ l.label }}</div>
            <el-tag :type="l.ok ? 'success' : 'danger'" effect="dark" size="large">{{ l.ok ? '正常' : '异常' }}</el-tag>
            <div class="light-sub">{{ l.sub }}</div>
          </el-card>
        </el-col>
      </el-row>
    </el-card>

    <el-card shadow="never" class="section-card">
      <template #header><span>配置详情</span></template>
      <el-descriptions :column="2" border>
        <el-descriptions-item label="中继 WebSocket">{{ data.relayWsUrl || '-' }}</el-descriptions-item>
        <el-descriptions-item label="中继 Base URL">{{ data.relayBaseUrl || '-' }}</el-descriptions-item>
        <el-descriptions-item label="管面 Admin URL">{{ data.relayAdminUrl || '-' }}</el-descriptions-item>
        <el-descriptions-item label="Device ID（脱敏）">{{ mask(data.deviceId) }}</el-descriptions-item>
        <el-descriptions-item label="API Key 已配置">
          <el-tag :type="data.apiKeyConfigured ? 'success' : 'danger'">{{ data.apiKeyConfigured ? '已配置' : '未配置' }}</el-tag>
        </el-descriptions-item>
        <el-descriptions-item label="Java 自动同步">
          <el-tag :type="data.javaSyncEnabled ? 'success' : 'danger'">{{ data.javaSyncEnabled ? '开启' : '关闭' }}</el-tag>
        </el-descriptions-item>
      </el-descriptions>
    </el-card>
    </template>
  </div>
</template>

<script setup lang="ts">
import { ref, onMounted } from 'vue'
import { userRelayApi } from '@/api/modules/user-relay'
import TitleArea from '@/components/business/TitleArea.vue'
import StateBlock from '@/components/common/StateBlock.vue'

const loading = ref(false)
const loadError = ref('')
const data = ref<any>({})
const lights = ref<any[]>([])

function mask(v?: string | null) {
  if (!v) return '-'
  return v.length <= 8 ? v : v.slice(0, 4) + '****' + v.slice(-4)
}

function buildLights(d: any) {
  lights.value = [
    { label: 'API Key', ok: !!d.apiKeyConfigured, sub: d.apiKeyConfigured ? '已配置' : '未配置' },
    { label: 'Device', ok: !!(d.deviceId && d.deviceId !== '-'), sub: d.deviceId ? '已登记' : '未登记' },
    { label: '自动同步', ok: !!d.javaSyncEnabled, sub: d.javaSyncEnabled ? 'ON' : 'OFF' },
    { label: '管面可达', ok: !!d.relayAdminUrl, sub: d.relayAdminUrl ? '已配置' : '未配置' }
  ]
}

async function load() {
  loading.value = true
  loadError.value = ''
  try {
    data.value = (await userRelayApi.getConfig()) as any
    buildLights(data.value)
  } catch (e: any) {
    data.value = {}
    lights.value = []
    loadError.value = e?.response?.data?.msg || e?.message || '配置加载失败'
  } finally {
    loading.value = false
  }
}

onMounted(load)
</script>

<style scoped lang="scss">
.mb-16 {
  margin-bottom: 16px;
}
.section-card {
  border-radius: var(--kk-radius-sm);
  margin-bottom: 16px;
}
.light-card {
  text-align: center;
}
.light-label {
  font-size: var(--kk-font-size-body);
  color: var(--el-text-color-regular);
  margin-bottom: 8px;
}
.light-sub {
  font-size: var(--kk-font-size-sm);
  color: var(--el-text-color-secondary);
  margin-top: 8px;
}
</style>
