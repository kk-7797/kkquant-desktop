/**
 * 顶部模式徽标：单机模式 / 在线模式一眼可见。
 *
 * 为什么放在标题栏而不是设置里：模式决定"数据在哪、算力从哪来"，属于必须一直
 * 可见的状态；藏进设置里会让用户在下单/回测前不知道自己现在吃的是本机还是云端。
 * 点击不直接切模式（切模式要清 token、改归属、写引擎意图，是个有副作用的原子动作），
 * 而是回到"选择模式"页，让用户看到两种模式的差别再决定。
 */
<script setup lang="ts">
import { computed } from 'vue'
import { useRouter } from 'vue-router'
import { useUserStore } from '@/stores/user'

const router = useRouter()
const userStore = useUserStore()

const isStandalone = computed(() => userStore.sessionMode === 'STANDALONE')

const label = computed(() => (isStandalone.value ? '单机模式' : '在线模式'))

const tip = computed(() =>
  isStandalone.value
    ? '数据只在本机（本地文件数据库），断网可用；客户端不收费，本机全流程（含实盘）开放。社区 / 市场需账号，云端运行 / 云端回测需先在在线模式里转存策略'
    : '客户端不设锁、不收费：本机全流程与云端运行 / 云端回测 / 托管 / 手机直控云端策略全部开放；策略可存云端，也可只留本机'
)

function onClick() {
  // Promise.resolve 包一层：push 在测试桩里可能返回 undefined
  void Promise.resolve(router.push('/login-entry')).catch(() => {})
}
</script>

<template>
  <button
    class="mode-badge"
    :class="isStandalone ? 'is-standalone' : 'is-online'"
    :title="tip"
    data-testid="mode-badge"
    @click="onClick"
  >
    <span class="mode-dot" />
    <span class="mode-label">{{ label }}</span>
  </button>
</template>

<style scoped lang="scss">
.mode-badge {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 22px;
  padding: 0 10px;
  border: 1px solid var(--kk-border-highlight);
  border-radius: var(--kk-radius-pill);
  background: transparent;
  color: var(--kk-text-secondary);
  font-size: var(--kk-font-size-xs);
  line-height: 1;
  cursor: pointer;
  transition: background-color var(--kk-transition-fast), color var(--kk-transition-fast);

  &:hover {
    background: var(--kk-bg-hover);
    color: var(--kk-text-primary);
  }

  .mode-dot {
    width: 6px;
    height: 6px;
    border-radius: 50%;
    flex-shrink: 0;
  }

  &.is-standalone .mode-dot {
    background: var(--kk-text-muted);
  }

  &.is-online .mode-dot {
    background: var(--kk-success, #22c55e);
  }
}
</style>
