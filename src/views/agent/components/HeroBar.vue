<!-- Hero 首屏（B3-4-1e）：日期/模式标签/总资产/三项迷你指标 + 动作入口。
     纯展示：账户口径、模式判断由父层经 props 传入；跳转/唤起智能体经事件上交父层。 -->
<template>
  <section class="wb-hero">
    <div class="wb-hero-main">
      <div class="wb-hero-kicker">
        {{ dateLine }} ·
        <b class="wb-scope-tag" :class="isLive ? 'is-live' : 'is-sim'">
          {{ isLive ? `实盘 · ${channelLabel} 快照` : '模拟盘 · 纸面账本' }}
        </b>
      </div>
      <div class="wb-hero-label">账户总资产</div>
      <div class="wb-hero-kpi font-numeric">
        {{ equityText }}
      </div>
      <div class="wb-hero-sub">
        {{ sub }}
      </div>
    </div>
    <div class="wb-hero-side">
      <div class="wb-mini">
        <span>持仓</span>
        <b class="font-numeric">{{ positionCount }}</b>
      </div>
      <div class="wb-mini">
        <span>最大单只</span>
        <b class="font-numeric">{{ maxWeight }}</b>
      </div>
      <div class="wb-mini">
        <span>信任</span>
        <b class="font-numeric">{{ trustLevel ?? '—' }}</b>
      </div>
    </div>
    <div class="wb-hero-actions">
      <!-- 左侧导航的「待确认」红色徽标数就是这里：首屏必须给一个能点到底部清单的入口，
           否则徽标说有 5 条、页面上却只剩一张 hero 卡，用户会以为丢了（2026-12-01 反馈）。
           实盘视图不加载模拟建议，这里连带不渲染，避免模拟文案串进实盘。 -->
      <el-button
        v-if="!isLive && adviceCount"
        size="small"
        @click="emit('decide')"
      >
        待你处理 ({{ adviceCount }})
      </el-button>
      <el-button
        size="small"
        :icon="Refresh"
        :loading="loading"
        @click="emit('refresh')"
      >
        刷新
      </el-button>
      <el-button size="small" @click="emit('gotoAlerts')">
        告警中心{{ p0Count ? ` (${p0Count})` : '' }}
      </el-button>
      <el-button
        size="small"
        type="primary"
        :icon="ChatDotRound"
        @click="emit('chat', chatPrompt)"
      >
        和策略智能体对话
      </el-button>
    </div>
  </section>
</template>

<script setup lang="ts">
import { ChatDotRound, Refresh } from '@element-plus/icons-vue'

defineProps<{
  dateLine: string
  isLive: boolean
  channelLabel: string
  equityText: string
  sub: string
  positionCount: number
  maxWeight: string
  trustLevel: string | null
  adviceCount: number
  loading: boolean
  p0Count: number
}>()

const emit = defineEmits<{
  decide: []
  refresh: []
  gotoAlerts: []
  chat: [prompt: string]
}>()

// 首屏智能体唤起的固定开场白；具体草稿 prompt 仍由父层 focusAgent 处理
const chatPrompt = '帮我梳理一下当前账户与策略的整体情况，并给出今天优先要做的事'
</script>

<style scoped lang="scss">
.wb-hero {
  display: flex;
  align-items: flex-end;
  flex-wrap: wrap;
  gap: 16px 24px;
  padding: 18px 20px 14px;
  border: 1px solid var(--kk-border);
  border-radius: var(--kk-radius-md);
  background:
    radial-gradient(560px 230px at 98% 0%, var(--kk-bg-badge), transparent 68%),
    var(--kk-bg-card);
  box-shadow: var(--kk-shadow-card);
}

.wb-hero-main {
  flex: 1 1 260px;
  min-width: 240px;
}

.wb-hero-kicker {
  font-size: var(--kk-font-size-xs);
  letter-spacing: 0.4px;
  color: var(--kk-text-muted);
}

/* 首屏身份标签：模式只在这里用色，涨跌仍走 finance 语义色 */
.wb-scope-tag {
  display: inline-block;
  padding: 1px 7px;
  border: 1px solid var(--kk-mode-accent-line);
  border-radius: var(--kk-radius-pill);
  background: var(--kk-mode-accent-soft);
  color: var(--kk-mode-accent);
  font-size: var(--kk-font-size-xs);
  font-weight: 600;
  vertical-align: 1px;
}

.wb-hero-label {
  margin-top: 4px;
  font-size: var(--kk-font-size-xs);
  color: var(--kk-text-muted);
}

.wb-hero-kpi {
  margin: 2px 0 4px;
  font-size: var(--kk-font-size-display-lg);
  font-weight: 700;
  letter-spacing: -0.5px;
  line-height: 1.05;
  color: var(--kk-text-primary);
}

.wb-hero-sub {
  font-size: var(--kk-font-size-dense-sm);
  color: var(--kk-text-muted);
}

.wb-hero-side {
  display: flex;
  gap: 26px;
  align-items: flex-end;
}

.wb-mini {
  display: flex;
  flex-direction: column;
  gap: 4px;

  span {
    font-size: var(--kk-font-size-dense-xs);
    color: var(--kk-text-muted);
  }

  b {
    font-size: var(--kk-font-size-xl-plus);
    font-weight: 600;
    color: var(--kk-text-primary);
  }
}

.wb-hero-actions {
  display: flex;
  gap: 6px;
  justify-content: flex-end;
  width: 100%;
  margin-top: 2px;
}
</style>
