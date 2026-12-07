<script setup lang="ts">
/**
 * 「这次在哪跑」选择器（D3 准入的唯一入口）。
 *
 * 设计取向：**灰显但列出原因**，不把云端选项藏起来。用户看不到选项时会猜
 * "是不是我权限不够"，看到"还只在本机，要先转存"才知道下一步做什么。
 *
 * 两段准入（见 `config/runTarget.ts`）：
 *  1. 会话必须在线——单机模式的策略只在本机，云端没有它的副本；
 *  2. 策略必须已 `cloud_linked`——否则先给"去转存"的引导，绝不静默上传。
 *
 * 第三条是现状：云端 runner 属 P3，这一栏先如实写明"通道未接通"，
 * 不让用户以为点了就能跑。接通后只需把 `cloudRunnerAvailable` 传 true。
 */
import { computed, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { useUserStore } from '@/stores/user'
import { checkRunTarget, type StrategyRunTarget } from '@/config/runTarget'
import { CLOUD_PAID_MESSAGE, hasCloudSubscription } from '@/config/entitlements'

const props = withDefaults(
  defineProps<{
    /** 当前策略的存储状态；列表/详情页从接口字段透传 */
    storageState?: 'local_only' | 'cloud_linked'
    /** 云端执行通道是否已接通（P3 之前恒 false） */
    cloudRunnerAvailable?: boolean
  }>(),
  { storageState: 'local_only', cloudRunnerAvailable: false }
)

const emit = defineEmits<{
  (e: 'select', target: StrategyRunTarget): void
  (e: 'transfer'): void
  (e: 'switch-mode'): void
}>()

const userStore = useUserStore()
const target = ref<StrategyRunTarget>('local')

const gate = computed(() =>
  checkRunTarget('cloud', {
    isOnline: userStore.isOnline,
    storageState: props.storageState
  })
)

/** 云端不可选的真实原因：先讲准入，再讲通道，两层都不许含糊（客户端不收费，不再有"钱"这一层） */
const cloudBlockedReason = computed(() => {
  if (!gate.value.ok) return gate.value.reason ?? ''
  // 裁决（2026-11-21）：客户端不设锁、不收费。这里只在将来恢复分档时才会有内容
  if (!hasCloudSubscription()) return CLOUD_PAID_MESSAGE
  if (!props.cloudRunnerAvailable) {
    return '云端执行通道尚未接入（P3）：现在只有本机可以真跑，接通后这里可直接切云端'
  }
  return ''
})

const cloudDisabled = computed(() => Boolean(cloudBlockedReason.value))

function selectLocal() {
  target.value = 'local'
  emit('select', 'local')
}

async function selectCloud() {
  if (!cloudBlockedReason.value) {
    target.value = 'cloud'
    emit('select', 'cloud')
    return
  }
  // 单机模式 → 引导去模式选择；只在本机 → 引导转存（转存要用户确认，不自动传）
  if (!gate.value.ok && gate.value.action === 'switch-mode') {
    try {
      await ElMessageBox.confirm(gate.value.reason ?? '云端运行需要在线模式', '云端运行需要在线模式', {
        type: 'warning',
        confirmButtonText: '去切模式',
        cancelButtonText: '留在本机'
      })
      emit('switch-mode')
    } catch {
      return
    }
    return
  }
  if (!gate.value.ok && gate.value.action === 'transfer') {
    try {
      await ElMessageBox.confirm(gate.value.reason ?? '这条策略还只在本机', '先转存到云端？', {
        type: 'warning',
        confirmButtonText: '去转存',
        cancelButtonText: '留在本机'
      })
      emit('transfer')
    } catch {
      return
    }
    return
  }
  ElMessage.warning(cloudBlockedReason.value)
}

defineExpose({ target, gate, cloudBlockedReason })
</script>

<template>
  <div class="rts" role="radiogroup" aria-label="运行位置">
    <span class="rts-label">运行位置</span>
    <button
      class="rts-opt"
      :class="{ active: target === 'local' }"
      role="radio"
      :aria-checked="target === 'local'"
      data-target="local"
      @click="selectLocal"
    >
      本机
    </button>
    <button
      class="rts-opt"
      :class="{ active: target === 'cloud', disabled: cloudDisabled }"
      role="radio"
      :aria-checked="target === 'cloud'"
      :aria-disabled="cloudDisabled"
      data-target="cloud"
      :title="cloudBlockedReason || '用云端算力运行这条策略'"
      @click="selectCloud"
    >
      云端
    </button>
    <span v-if="cloudBlockedReason" class="rts-reason" data-role="reason">{{ cloudBlockedReason }}</span>
  </div>
</template>

<style scoped>
.rts {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.rts-label {
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-tertiary, #8b9198);
}
.rts-opt {
  padding: 4px 12px;
  border-radius: var(--kk-radius-control);
  border: 1px solid var(--kk-border, #2a2a2a);
  background: transparent;
  color: var(--kk-text-secondary, #cfd3d8);
  font-size: var(--kk-font-size-sm);
  cursor: pointer;
}
.rts-opt.active {
  border-color: var(--kk-brand, #d8a24a);
  color: var(--kk-brand, #d8a24a);
}
.rts-opt.disabled {
  color: #5c6167;
  border-style: dashed;
  cursor: not-allowed;
}
.rts-reason {
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-muted, #6b7178);
  max-width: 460px;
}
</style>
