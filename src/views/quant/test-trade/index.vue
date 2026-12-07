<template>
  <div class="test-trade-page">
    <TitleArea title="量化全链路测试" subtitle="发送一笔「无效交易」（不存在的标的）到 guling 中继 → 同花顺，验证 vue→java→ guling 中继→同花顺 链路连通性" />

    <el-card shadow="never">
      <div class="row">
        <el-input v-model="deviceId" placeholder="deviceId（可选，留空用默认设备）" clearable style="width: 320px" />
        <el-button type="primary" :loading="testing" @click="send">发送无效交易</el-button>
      </div>
      <el-alert type="info" :closable="false" title="说明：该接口仅发送无效交易（标的 999999.SH / 价格 0.01），同花顺必然拒绝，用于验证链路而非真实下单。" style="margin: 12px 0" />
      <pre class="box" v-if="reply">{{ JSON.stringify(reply, null, 2) }}</pre>
    </el-card>
  </div>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import ElMessage from 'element-plus/es/components/message/index'
import { sendInvalidTrade } from '@/api/modules/quant-tools'
import TitleArea from '@/components/business/TitleArea.vue'

defineOptions({ name: 'QuantTestTrade' })

const deviceId = ref('')
const testing = ref(false)
const reply = ref<any>(null)

async function send() {
  testing.value = true
  try {
    const r = await sendInvalidTrade(deviceId.value || undefined)
    reply.value = (r as any)?.data?.data
  } catch (e) {
    // 中继/网关不通时必须给人看懂的一句话，而不是静默无反应
    ElMessage.error(e instanceof Error ? e.message : '无效交易未能送达中继')
  } finally { testing.value = false }
}
</script>

<style scoped>
.test-trade-page { padding: 20px; }
.row { display: flex; gap: 12px; align-items: center; flex-wrap: wrap; }
.box { background: var(--el-fill-color-light); padding: 12px; border-radius: var(--kk-radius-xs); font-size: var(--kk-font-size-sm); max-height: 420px; overflow: auto; white-space: pre-wrap; }
</style>
