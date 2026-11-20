<template>
  <div class="tm-wrap">
    <div class="trading-mode-switch" :class="{ 'is-live': isLive }" role="tablist" aria-label="账户视图">
      <button
        type="button"
        class="tm-btn tm-sim"
        :class="{ active: isSim, busy: saving }"
        role="tab"
        :aria-selected="isSim"
        :disabled="saving || switching"
        @click="switchMode('SIM')"
      >
        <span class="tm-dot" />
        模拟盘
      </button>
      <button
        type="button"
        class="tm-btn tm-live"
        :class="{ active: isLive, busy: saving || switching, 'dot-ok': liveLevel === 'ok', 'dot-warn': liveLevel === 'warn' }"
        role="tab"
        :aria-selected="isLive"
        :disabled="saving || switching"
        :title="liveTitle"
        @click="switchMode('LIVE')"
      >
        <span class="tm-dot" />
        实盘{{ liveUnlocked ? '' : ' · 未解锁' }}
      </button>
    </div>
    <span v-if="liveHint" class="tm-hint" :class="`is-${liveLevel}`" :title="liveHint">{{ liveHint }}</span>
  </div>

  <RewardUnlockDialog
    v-model="rewardDialogVisible"
    feature="live_trading"
    @unlocked="onUnlocked"
  />
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { storeToRefs } from 'pinia'
import { ElMessage, ElMessageBox } from 'element-plus'
import { useTradingModeStore } from '@/stores/trading-mode'
import { useUserStore } from '@/stores/user'
import type { TradingMode } from '@/types/trading-mode'
import RewardUnlockDialog from '@/components/business/RewardUnlockDialog.vue'
import { cachedRewardUnlocked, fetchRewardStatus } from '@/config/rewards'
import { getLocalTradeChannels, type LocalTradeChannel } from '@/api/modules/local'
import { useEngineStatus } from '@/composables/useEngineStatus'

/**
 * 模拟 / 实盘 账户视图开关（桌面端常驻状态栏）
 *
 * 与手机端共用后端设置键 `quant.trading_mode`，任一端切换后其它端初始化即同步。
 * 注意必须走 storeToRefs：直接读 store.mode 拿到的是 ref 对象，比较会失真。
 *
 * 实盘是高危能力：未打赏解锁时先弹兑换码；已解锁也要二次确认，避免误触。
 */
const tradingMode = useTradingModeStore()
const { mode, isSim, isLive, saving } = storeToRefs(tradingMode)
const userStore = useUserStore()

const liveUnlocked = ref(cachedRewardUnlocked('live_trading'))
const rewardDialogVisible = ref(false)

/** 单机模式没有服务端写入口：只落本地，不能当作"保存失败"回滚 */
const localOnly = computed(() => userStore.sessionMode !== 'ONLINE')

// --- 实盘通道状态：B5 改为订阅全局单例，不再 30s 独立轮询 ---
const engine = useEngineStatus()
/** force 探测的结果（绕过引擎 5s 缓存）仍由本组件持有；平时用单例共享的那份 */
const forcedChannels = ref<LocalTradeChannel[] | null>(null)
const liveChannels = computed(() => forcedChannels.value ?? (engine.channels.value as LocalTradeChannel[]))
const channelProbed = computed(() => forcedChannels.value !== null || engine.lastUpdatedAt.value !== null)
const channelError = ref('')
/** force 探测期间按钮置灰：FQGate 侧可能要 1~3 秒，避免用户以为点击没反应 */
const probing = ref(false)
/** 切换流程进行中（含确认框）：防止连点重复弹框 */
const switching = ref(false)

const channelReady = (c: LocalTradeChannel) =>
  Boolean(c.pregate?.live_allowed) || c.pregate?.status === 'ready'

function channelCode(c: LocalTradeChannel) {
  const code = c.spec?.code || ''
  if (code === 'fqgate') return 'FQGate'
  if (code === 'guling') return 'guling-trader'
  return code || '通道'
}

function channelReason(c: LocalTradeChannel) {
  return c.pregate?.block_reason || (c.enablement?.blockers || []).join('；') || ''
}

/**
 * 面向用户的一句话状态。
 * 状态栏与确认框都用它，避免把引擎原文（host_limited / xiadan_previous_lua_execution_unfinished）
 * 直接甩给用户；完整原文保留在「渠道管理」页的「技术明细」里。
 */
function channelStateText(c: LocalTradeChannel) {
  const status = c.pregate?.status || ''
  if (status === 'login_required') return '交易客户端未登录'
  if (status === 'query_blocked') return '交易端查询被卡住'
  if (status === 'not_available') return '通道未实现'
  const codes = c.enablement?.blocker_codes || []
  if (codes.includes('token_missing')) return '下单令牌未配置'
  if (codes.includes('allow_live_off')) return '只预演不发包'
  const raw = channelReason(c).split(/[；;。]/)[0]
  return raw.length > 22 ? `${raw.slice(0, 22)}…` : raw
}

/** 只显示桌面端支持的通道（qmt / paper 这类"规划中"不参与实盘状态判断） */
const desktopChannels = computed(() =>
  liveChannels.value.filter((c) => c.spec?.desktop_supported !== false)
)

/** 就绪的通道 / 未就绪的通道（含原因） */
const readyList = computed(() => desktopChannels.value.filter(channelReady))
const blockedList = computed(() => desktopChannels.value.filter((c) => !channelReady(c)))

const liveLevel = computed<'ok' | 'warn' | 'unknown'>(() => {
  if (!channelProbed.value) return 'unknown'
  return readyList.value.length > 0 ? 'ok' : 'warn'
})

const liveHint = computed(() => {
  if (channelError.value) return `实盘通道：读取失败（${channelError.value}）`
  if (!channelProbed.value) return ''
  if (readyList.value.length > 0) {
    const names = readyList.value.map(channelCode).join('、')
    const blocked = blockedList.value.map(channelCode)
    return blocked.length ? `实盘通道：${names} 就绪 · ${blocked.join('、')} 未就绪` : `实盘通道：${names} 就绪`
  }
  // 没就绪通道时把首要原因带出来（"在线"不等于"可下单"：PreGate 会拦）
  const first = blockedList.value[0]
  const reason = first ? channelStateText(first) : ''
  return reason ? `实盘通道：暂无就绪通道（${channelCode(first)}：${reason}）` : '实盘通道：暂无就绪通道'
})

const liveTitle = computed(() => {
  if (!liveUnlocked.value) return '实盘需打赏解锁'
  if (readyList.value.length === 0 && channelProbed.value) return '当前没有可启动实盘的通道，点开看原因'
  return '切换到实盘账户（真实资金）'
})

/** 主动探测：force=true 时绕过引擎 5s 缓存；否则直接刷新单例 */
async function probeChannels(force = false) {
  if (!force) {
    await engine.refreshNow()
    channelError.value = engine.engineError.value ? '本机引擎不可达' : ''
    return
  }
  probing.value = true
  try {
    const res = await getLocalTradeChannels(true)
    forcedChannels.value = res.channels || []
    channelError.value = res.ok ? '' : '引擎返回异常'
  } catch (e) {
    channelError.value = (e as Error)?.message || '本机引擎不可达'
  } finally {
    probing.value = false
  }
}

/** 切换实盘前的状态说明（逐通道列出真实原因） */
function liveStateText(): string {
  if (channelError.value) return `无法读取通道状态：${channelError.value}（先确认本机引擎在运行）`
  if (!desktopChannels.value.length) return '尚未探测到交易通道'
  return desktopChannels.value
    .map((c) => (channelReady(c) ? `${channelCode(c)}：就绪` : `${channelCode(c)}：未就绪（${channelStateText(c) || '原因未知'}）`))
    .join('\n')
}

async function refreshStatus() {
  // 单机/弱网时这个请求会失败：失败就沿用本地缓存的解锁状态，
  // 否则异常会把后面的确认弹窗整段吞掉（实测：点实盘没反应）。
  try {
    const status = await fetchRewardStatus()
    liveUnlocked.value = Boolean(status.unlocked.live_trading)
  } catch {
    liveUnlocked.value = cachedRewardUnlocked('live_trading')
  }
}

async function switchMode(next: TradingMode) {
  if (mode.value === next || saving.value || switching.value) return
  switching.value = true
  try {
    if (next === 'LIVE') {
      // 单机/离线只认本地解锁缓存：等云端打赏接口会让按钮长时间"点了没反应"
      if (!localOnly.value) await refreshStatus()
      if (!liveUnlocked.value) {
        rewardDialogVisible.value = true
        return
      }
      // 用已有通道状态立即弹确认；force 探测放后台（FQGate 实测 1~3s，不能卡住按钮）
      void probeChannels(true)
      const noReady = channelProbed.value && readyList.value.length === 0
      try {
        await ElMessageBox.confirm(
          [
            '切换后账户视图会指向实盘：接下来的下单与持仓都是真实资金。',
            '',
            '当前交易通道：',
            liveStateText(),
            noReady ? '\n注意：当前没有就绪通道，切过去后启动实盘仍会被引擎拒绝（不会伪造成交）。' : ''
          ].join('\n'),
          '切换到实盘账户？',
          {
            type: noReady ? 'error' : 'warning',
            confirmButtonText: noReady ? '仍切换（只改视图）' : '确认切换实盘',
            cancelButtonText: '留在模拟盘',
            confirmButtonClass: noReady ? '' : 'el-button--danger',
            customClass: 'tm-confirm-box'
          }
        )
      } catch {
        return
      }
    }
    const res = await tradingMode.setMode(next, { localOnly: localOnly.value })
    if (next === 'LIVE') {
      ElMessage.success(
        res.synced ? '已切换到实盘（真实资金）' : '已切换到实盘（仅本机生效，未同步到网页端）'
      )
    } else {
      ElMessage.success(res.synced ? '已切换到模拟盘' : '已切换到模拟盘（仅本机生效）')
    }
    void probeChannels(false)
  } catch (e) {
    ElMessage.error((e as Error)?.message || '模式没保存成功，已回滚')
  } finally {
    switching.value = false
  }
}

onMounted(() => {
  void probeChannels(false)
})
onUnmounted(() => {
  engine.dispose()
})

async function onUnlocked() {
  liveUnlocked.value = true
  // 解锁后不自动切换：用户仍需要看到一次实盘确认
}
</script>

<style scoped lang="scss">
.tm-wrap {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
}

.tm-hint {
  font-size: 11px;
  line-height: 1;
  color: var(--kk-text-muted);
  max-width: 320px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;

  &.is-ok {
    color: var(--kk-color-success, #22c55e);
  }

  &.is-warn {
    color: var(--el-color-warning);
  }

  &.is-unknown {
    color: var(--kk-text-muted);
  }
}

.trading-mode-switch {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  padding: 3px;
  border-radius: 999px;
  background: var(--kk-bg-elevated, rgba(148, 163, 184, 0.12));
  border: 1px solid transparent;
  transition: border-color 0.15s ease, background 0.15s ease;

  &.is-live {
    border-color: rgba(224, 101, 63, 0.45);
    background: rgba(224, 101, 63, 0.12);
  }
}

.tm-btn {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  min-width: 62px;
  height: 22px;
  padding: 0 10px;
  border: none;
  border-radius: 999px;
  background: transparent;
  color: var(--kk-text-muted);
  font-size: 11px;
  line-height: 22px;
  cursor: pointer;
  transition: background 0.15s ease, color 0.15s ease;

  .tm-dot {
    width: 6px;
    height: 6px;
    border-radius: 50%;
    background: currentColor;
    opacity: 0.55;
  }

  &:hover:not(.active) {
    color: var(--kk-text-primary);
  }

  &.tm-sim.active {
    background: var(--kk-color-success, #22c55e);
    color: #fff;
    font-weight: 600;

    .tm-dot {
      opacity: 1;
      background: #fff;
    }
  }

  &.tm-live.active {
    background: var(--kk-color-danger, #e0653f);
    color: #fff;
    font-weight: 600;

    .tm-dot {
      opacity: 1;
      background: #fff;
    }
  }

  &.busy {
    opacity: 0.6;
    cursor: progress;
  }

  /* 实盘按钮上的状态点：绿=有就绪通道，黄=无就绪通道，默认=未知 */
  &.tm-live .tm-dot {
    background: currentColor;
  }

  &.tm-live.dot-ok .tm-dot {
    background: var(--kk-color-success, #22c55e);
    opacity: 1;
  }

  &.tm-live.dot-warn .tm-dot {
    background: var(--el-color-warning);
    opacity: 1;
  }
}
</style>

<style lang="scss">
/* 切换实盘确认框里按行展示通道状态（ElMessageBox 挂在 body 上，不能用 scoped） */
.tm-confirm-box .el-message-box__message p {
  white-space: pre-line;
  line-height: 1.7;
}
</style>
