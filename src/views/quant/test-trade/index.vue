<template>
  <div class="test-trade-page">
    <PageHeader
      title="量化全链路测试"
      description="发送一笔无效交易到中继 → 券商，验证前端→网关→中继→券商链路连通性；该接口不构成真实下单。"
    />

    <PageCard title="链路探测">
      <div class="row">
        <el-input v-model="deviceId" placeholder="deviceId（可选，留空用默认设备）" clearable style="width: 320px" />
        <el-button type="primary" :loading="testing" @click="send">发送无效交易</el-button>
      </div>
      <el-alert
        type="info"
        :closable="false"
        title="说明：该接口仅发送无效交易（标的 999999.SH / 价格 0.01），券商必然拒绝，用于验证链路而非真实下单。"
        style="margin: 12px 0"
      />
      <ResultFields :data="reply" empty-text="暂无链路测试回执" />
    </PageCard>
  </div>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import ElMessage from 'element-plus/es/components/message/index'
import { sendInvalidTrade } from '@/api/modules/quant-tools'
import PageHeader from '@/components/business/PageHeader.vue'
import PageCard from '@/components/business/PageCard.vue'
import ResultFields from '@/components/business/ResultFields.vue'
import { unwrapApi } from '@/utils/api-response'

defineOptions({ name: 'QuantTestTrade' })

const deviceId = ref('')
const testing = ref(false)
const reply = ref<Record<string, unknown> | null>(null)

function errTextOf(e: unknown, fallback: string): string {
  if (e instanceof Error && e.message) return e.message
  if (typeof e === 'string' && e) return e
  return fallback
}

async function send() {
  testing.value = true
  try {
    const r = await sendInvalidTrade(deviceId.value || undefined)
    reply.value = unwrapApi<Record<string, unknown>>(r)
  } catch (e) {
    // 中继/网关不通时必须给人看懂的一句话，而不是静默无反应
    ElMessage.error(errTextOf(e, '无效交易未能送达中继'))
  } finally {
    testing.value = false
  }
}
</script>

<style scoped>
.test-trade-page { padding: 20px; }
.row { display: flex; gap: 12px; align-items: center; flex-wrap: wrap; }
</style>
