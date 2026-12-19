<script setup lang="ts">
import { computed } from 'vue'
import type { LocalChannelAccount } from '@/api/modules/local'
import { channelLabelText } from '@/utils/channel-label'
import { liveFundsText } from '@/utils/runs-view'

const props = defineProps<{
  account: LocalChannelAccount | null
  available: number | null
  loading: boolean
  error: string
  at: string
  channel: string
}>()

const emit = defineEmits<{ (e: 'refresh'): void }>()

const chName = computed(() => channelLabelText(props.channel))
</script>

<template>
  <div class="live-funds">
    <div class="lf-head">
      <span class="lf-name">
        {{ account?.account?.accountName || `${chName} 账户（未读取）` }}
      </span>
      <span class="lf-tag" :class="{ off: account?.account?.loggedIn !== true }">
        {{ account?.account?.loggedIn === true ? `${chName} 已登录` : `${chName} 未登录` }}
      </span>
      <el-button size="small" :loading="loading" @click="emit('refresh')">
        刷新资金
      </el-button>
    </div>
    <div class="lf-grid">
      <div class="lf-cell">
        <label>可用资金</label>
        <b>{{ liveFundsText(available) }}</b>
      </div>
      <div class="lf-cell">
        <label>总资产</label>
        <b>{{ liveFundsText(account?.account?.totalAsset) }}</b>
      </div>
      <div class="lf-cell">
        <label>持仓市值</label>
        <b>{{ liveFundsText(account?.account?.marketValue) }}</b>
      </div>
    </div>
    <div v-if="error" class="lf-warn">{{ error }}</div>
    <div v-else-if="account?.account?.partial" class="lf-warn">
      部分字段券商未提供（{{ (account?.account?.missingFields || []).join('、') || '见 warnings' }}）
    </div>
    <div class="lf-note">
      本次运行额度已按该可用资金自动填入（只读；要改额度请在该端出入金后点「刷新资金」）。
      实盘下单额度以{{ chName }} 可用资金为准（{{ at ? '快照 ' + at.slice(0, 19).replace('T', ' ') : '尚未同步' }}），
      启动时引擎会再回读一次核验。
    </div>
  </div>
</template>

<style scoped lang="scss">
/* 实盘资金卡：券商账户名 + 可用资金/总资产/持仓市值 + 同步时间 */
.live-funds {
  width: 100%;
  padding: 10px 12px;
  border: 1px solid var(--kk-border);
  border-radius: var(--kk-radius-md);
  background: var(--kk-bg-card);
}

.lf-head {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 8px;

  .lf-name {
    font-size: var(--kk-font-size-body);
    font-weight: 600;
    color: var(--kk-text-primary);
  }

  .lf-tag {
    padding: 0 6px;
    border: 1px solid var(--kk-a-brand-340);
    border-radius: var(--kk-radius-xs);
    color: var(--kk-brand);
    font-size: var(--kk-font-size-xs);
    line-height: 18px;

    &.off {
      border-color: var(--kk-border);
      color: var(--kk-text-muted);
    }
  }
}

.lf-grid {
  display: flex;
  flex-wrap: wrap;
  gap: 18px;
}

.lf-cell {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 110px;

  label {
    font-size: var(--kk-font-size-dense-sm);
    color: var(--kk-text-muted);
  }

  b {
    font-size: var(--kk-font-size-md);
    font-weight: 600;
    color: var(--kk-text-primary);
    font-family: var(--kk-font-family-numeric);
  }
}

.lf-warn {
  margin-top: 8px;
  color: var(--el-color-warning);
  font-size: var(--kk-font-size-sm);
}

.lf-note {
  margin-top: 8px;
  font-size: var(--kk-font-size-dense-sm);
  line-height: 1.5;
  color: var(--kk-text-muted);
}
</style>