<script setup lang="ts">
/**
 * 实盘模式警示条（2026-11-22）。
 *
 * 用户要求实盘 / 模拟切换时用主题色强区分。只把按钮变红还不够——
 * 实盘是"花真钱"，必须在整个窗口顶部留一条一直在的红色横条，
 * 让用户哪怕刚切完页、刚滚动完，也知道现在动的是真实资金。
 *
 * 切回模拟盘走 trading-mode store（与状态栏开关同一套保存/回滚逻辑），
 * 在线模式会同步到服务端，单机模式只落本地。
 */
import { computed } from 'vue'
import { storeToRefs } from 'pinia'
import { ElMessage } from 'element-plus'
import { WarningFilled } from '@element-plus/icons-vue'
import { useTradingModeStore } from '@/stores/trading-mode'
import { useUserStore } from '@/stores/user'

const tradingMode = useTradingModeStore()
const { isLive, saving } = storeToRefs(tradingMode)
const userStore = useUserStore()

const localOnly = computed(() => userStore.sessionMode !== 'ONLINE')

async function backToSim() {
  if (saving.value) return
  try {
    const res = await tradingMode.setMode('SIM', { localOnly: localOnly.value })
    ElMessage.success(res.synced ? '已切回模拟盘（虚拟资金）' : '已切回模拟盘（仅本机生效）')
  } catch (e) {
    ElMessage.error((e as Error)?.message || '切回模拟盘没保存成功，已回滚')
  }
}
</script>

<template>
  <div v-if="isLive" class="live-banner" data-testid="live-trading-banner">
    <span class="lb-tag">实盘</span>
    <el-icon class="lb-icon"><WarningFilled /></el-icon>
    <span class="lb-text">
      当前为实盘模式：下单、持仓与风控强平都指向<strong>真实资金</strong>
    </span>
    <button type="button" class="lb-action" :disabled="saving" @click="backToSim">
      切回模拟盘
    </button>
  </div>
</template>

<style scoped lang="scss">
.live-banner {
  display: flex;
  align-items: center;
  gap: 8px;
  flex: 0 0 auto;
  height: 32px;
  padding: 0 14px;
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-primary);
  background: linear-gradient(90deg, var(--kk-danger-deep) 0%, var(--kk-danger) 55%, var(--kk-danger-bright) 100%);
  border-bottom: 1px solid var(--kk-a-b-250);
  letter-spacing: 0.2px;
  animation: live-banner-in 220ms ease-out;
}

.lb-tag {
  flex: 0 0 auto;
  padding: 1px 7px;
  border-radius: var(--kk-radius-pill);
  background: var(--kk-a-b-280);
  font-size: var(--kk-font-size-xs);
  font-weight: 700;
}

.lb-icon {
  font-size: var(--kk-font-size-base);
  animation: live-pulse 2s ease-in-out infinite;
}

.lb-text {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;

  strong {
    font-weight: 700;
  }
}

.lb-action {
  margin-left: auto;
  flex: 0 0 auto;
  height: 22px;
  padding: 0 10px;
  border: 1px solid var(--kk-a-w-650);
  border-radius: var(--kk-radius-pill);
  background: var(--kk-a-w-120);
  color: var(--kk-text-primary);
  font-size: var(--kk-font-size-xs);
  cursor: pointer;
  transition: background-color var(--kk-transition-fast);

  &:hover:not(:disabled) {
    background: var(--kk-a-w-240);
  }

  &:disabled {
    opacity: 0.6;
    cursor: progress;
  }
}

@keyframes live-pulse {
  0%, 100% { opacity: 1; }
  50% { opacity: 0.55; }
}

@keyframes live-banner-in {
  from {
    opacity: 0;
    transform: translateY(-6px);
  }
  to {
    opacity: 1;
    transform: translateY(0);
  }
}
</style>
