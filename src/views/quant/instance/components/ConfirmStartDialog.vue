<template>
  <el-dialog v-model="showModel" title="实盘启动确认" width="480px" :append-to-body="true">
    <div class="confirm-content">
      <el-alert type="warning" :closable="false" show-icon>
        <template #title>即将启动实盘交易</template>
        <div class="confirm-checks">
          请确认以下事项：<br />
          1. 已充分回测并了解策略风险<br />
          2. 账户余额充足，风控规则已配置<br />
          3. 所选交易渠道在线可用（渠道见下方明细）
        </div>
      </el-alert>

      <el-alert type="info" :closable="false" show-icon class="gate-note">
        实盘逐笔确认闸门尚未上线：当前即使确认，服务端也会拒绝启动；本确认仅用于核对启动参数。
      </el-alert>

      <div class="confirm-detail">
        <div class="confirm-row">
          <span>策略：</span><strong>{{ confirmTarget?.strategyName || '—' }}</strong>
        </div>
        <div class="confirm-row">
          <span>版本：</span><strong>v{{ confirmTarget?.version || '—' }}</strong>
        </div>
        <div class="confirm-row">
          <span>账户：</span><strong>{{ confirmTarget?.accountId || '默认账户' }}</strong>
        </div>
        <div class="confirm-row">
          <span>渠道：</span>
          <strong :title="channelMeta.desc">{{ channelMeta.label }}</strong>
        </div>
        <div class="confirm-row">
          <span>初始资金：</span><strong>{{ capitalText }}</strong>
        </div>
      </div>
    </div>
    <template #footer>
      <el-button @click="showModel = false">取消</el-button>
      <el-button type="primary" @click="$emit('confirm')">确认启动</el-button>
    </template>
  </el-dialog>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import type { InstanceItemLike } from '../composables/useInstanceOps'
import { channelLabel } from '@/utils/channel-label'

const props = defineProps<{
  modelValue: boolean
  confirmTarget: InstanceItemLike | null
}>()

const emit = defineEmits<{
  (e: 'update:modelValue', v: boolean): void
  (e: 'confirm'): void
}>()

const showModel = computed({
  get: () => props.modelValue,
  set: (v) => emit('update:modelValue', v),
})

/** 渠道人话标签；缺省「未指定」，不回退 relay */
const channelMeta = computed(() => channelLabel(props.confirmTarget?.brokerName as string | undefined))

/** 初始资金两位小数；取不到显示 —，不补 0 */
const capitalText = computed(() => {
  const v = props.confirmTarget?.initialCapital
  const n = Number(v)
  if (v == null || v === '' || !Number.isFinite(n)) return '—'
  return n.toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
})
</script>

<style scoped>
.confirm-checks {
  margin-top: 8px;
  font-size: var(--kk-font-size-body);
  line-height: 1.8;
}

.gate-note {
  margin-top: 12px;
}

.confirm-detail {
  margin-top: 16px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.confirm-row {
  display: flex;
  justify-content: space-between;
  gap: 16px;
  font-size: var(--kk-font-size-body);
}

.confirm-row span {
  color: var(--kk-text-tertiary, #909399);
}

.confirm-row strong {
  color: var(--kk-text-primary, #1c2128);
  text-align: right;
  word-break: break-all;
}
</style>
