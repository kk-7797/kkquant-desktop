<template>
  <div class="agent-status-bar">
    <div class="left">
      <el-radio-group class="market" :model-value="market.id" size="small" @change="onMarketChange">
        <el-radio-button v-for="m in market.markets" :key="m.id" :value="m.id">{{ m.label }}</el-radio-button>
      </el-radio-group>

      <span class="item" :class="{ ok: relay.connected, warn: !relay.connected }" :title="relayTip">
        <el-icon><Connection /></el-icon>
        行情通道: {{ relayLabel }}
      </span>
      <span class="item"><el-icon><Wallet /></el-icon> 券商: {{ market.meta.liveTrading ? '模拟盘' : '不适用' }}</span>
    </div>

    <div class="right">
      <span class="item" :class="{ warn: !modelsOk }" :title="modelsTip">
        <el-icon><Cpu /></el-icon>
        模型: {{ modelsLabel }}
      </span>
      <span class="item">Token: {{ totalTokens.toLocaleString() }}</span>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted, onUnmounted } from 'vue'
import { Connection, Wallet, Cpu } from '@element-plus/icons-vue'
import { useMarketStore, type MarketId } from '@/stores/market'
import { useChatStore } from '@/stores/chat'
import { useAgentModelStore } from '@/stores/agent'
import { getMonitorRelayStatus } from '@/api/modules/quant'
import { unwrapApi } from '@/utils/api-response'
import { hasRealLogin } from '@/agent/auth-bridge'

const market = useMarketStore()
const chat = useChatStore()
const models = useAgentModelStore()

const relay = ref({ connected: false, latencyMs: null as number | null, message: '', suggestion: '' })

const relayLabel = computed(() => {
  if (!hasRealLogin()) return '未登录（演示数据）'
  if (relay.value.connected) return relay.value.latencyMs ? `已连接 ${relay.value.latencyMs}ms` : '已连接'
  return '未连接'
})

/** 悬停显示交易通道给出的具体原因与修复建议，避免只看到一个"未连接" */
const relayTip = computed(() => {
  if (!hasRealLogin()) return '登录后显示真实行情通道状态'
  if (relay.value.connected) return '行情通道（云端中继）已连接'
  const parts = [relay.value.message, relay.value.suggestion].filter(Boolean)
  const base = '这是云端行情中继（kk-relay）通道，和底部状态条的「本机行情源」（kkdate）是两条链路：它离线只影响云端推送与手机远程，本机行情与回测不受影响'
  return parts.length ? `${parts.join('；')}。${base}` : base
})

const modelsOk = computed(() => models.enabledCount > 0)
const modelsLabel = computed(() => {
  if (!modelsOk.value) return '未配置'
  if (chat.lastModel) return chat.lastModel
  // 只有一条"KK 网关"内置配置时，别写成"1 个渠道"让人以为有多模型可选
  const byok = models.configs.filter((m) => m.providerType !== 'gateway' && m.apiKey)
  if (!byok.length) return models.hasByok ? `${models.enabledCount} 个渠道` : 'KK 网关（服务端）'
  return `${models.enabledCount} 个渠道`
})
const modelsTip = computed(() => {
  if (!modelsOk.value) return '尚未配置任何模型，点右侧面板齿轮「模型设置」'
  if (!chat.lastModel) return '走后端 kk-ai 网关推理；渠道健康状态在「模型设置 → 服务端 AI 渠道」里查看并可测试'
  return `最近一次使用：${chat.lastModel}`
})

const totalTokens = computed(() => chat.usage.promptTokens + chat.usage.completionTokens)

function onMarketChange(v: string | number | boolean | undefined) {
  market.setMarket(String(v) as MarketId)
}

async function loadRelay() {
  if (!hasRealLogin()) {
    relay.value = { connected: false, latencyMs: null, message: '', suggestion: '' }
    return
  }
  try {
    const raw = unwrapApi<Record<string, unknown>>(await getMonitorRelayStatus())
    relay.value = {
      connected: Boolean(raw?.connected),
      latencyMs: typeof raw?.latencyMs === 'number' ? (raw.latencyMs as number) : null,
      message: typeof raw?.message === 'string' ? (raw.message as string) : '',
      suggestion: typeof raw?.suggestion === 'string' ? (raw.suggestion as string) : '',
    }
  } catch {
    relay.value = { connected: false, latencyMs: null, message: '交易通道状态接口请求失败', suggestion: '' }
  }
}

let timer: number | null = null

onMounted(() => {
  void loadRelay()
  timer = window.setInterval(() => void loadRelay(), 30_000)
})

onUnmounted(() => {
  if (timer !== null) {
    window.clearInterval(timer)
    timer = null
  }
})
</script>

<style scoped lang="scss">
.agent-status-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  height: 26px;
  flex: 0 0 auto;
  padding: 0 12px;
  font-size: var(--kk-font-size-xs);
  color: var(--el-text-color-secondary);
  background: var(--kk-bg-card);
  border-top: 1px solid var(--el-border-color-light);
}

.left,
.right {
  display: flex;
  align-items: center;
  gap: 14px;
}

.item {
  display: flex;
  align-items: center;
  gap: 4px;
  white-space: nowrap;
}

.market {
  :deep(.el-radio-button__inner) {
    padding: 2px 10px;
    font-size: var(--kk-font-size-xs);
  }
}

.ok {
  color: var(--el-color-success);
}

.warn {
  color: var(--el-color-warning);
}
</style>
