<script setup lang="ts">
/**
 * 环境自检三卡（P0-2，实施方案 §5.1）
 *
 * 三张并列状态卡：AI 模型 / 本机引擎 / 行情连接。每张卡标注就绪程度，
 * 缺什么、怎么修直接写在卡上；检测接口失败走白话降级，不抛原始报文。
 * 修复动作（打开模型设置 / 环境设置对话框）由父级 Settings 持有，这里只 emit。
 */
import { computed, onMounted, ref } from 'vue'
import { getLocalHealth, getPythonChoice, type LocalHealth, type PythonChoiceInfo } from '@/api/modules/local'
import { useAgentModelStore } from '@/stores/agent'
import { useUserStore } from '@/stores/user'
import { marketStatusText, type Tone } from '@/utils/personal-workbench'

const emit = defineEmits<{
  (e: 'open-model'): void
  (e: 'open-env'): void
}>()

const models = useAgentModelStore()
const userStore = useUserStore()

const health = ref<LocalHealth | null>(null)
const engineError = ref('')
const choice = ref<PythonChoiceInfo | null>(null)
const loading = ref(true)

/** 在线模式下本机引擎按需启动（默认不常驻），「没响应」不等于环境坏了 */
const engineIdle = computed(() => userStore.isOnline && !health.value && !loading.value)

interface EnvCard {
  key: string
  title: string
  tone: Tone
  desc: string
  items?: { label: string; value: string; tone: Tone }[]
  actionLabel?: string
  note?: string
}

async function refresh() {
  loading.value = true
  const [h, c] = await Promise.allSettled([getLocalHealth(), getPythonChoice()])
  if (h.status === 'fulfilled') {
    health.value = h.value
    engineError.value = ''
  } else {
    health.value = null
    engineError.value = h.reason instanceof Error ? h.reason.message : '本机量化引擎未响应'
  }
  choice.value = c.status === 'fulfilled' ? c.value : null
  loading.value = false
}

onMounted(refresh)

const modelCard = computed<EnvCard>(() => {
  const ready = models.enabledCount > 0
  return {
    key: 'model',
    title: 'AI 模型',
    tone: ready ? 'ok' : 'warn',
    desc: ready
      ? `已启用 ${models.enabledCount} 个配置${models.hasByok ? '（含自有密钥）' : '（服务端网关）'}`
      : '还没有可用的模型配置；一句话生成策略、白话解释指标都需要模型',
    actionLabel: '打开模型设置',
    note: '自有密钥经加密存本机，不上传服务端',
  }
})

const engineCard = computed<EnvCard>(() => {
  if (!health.value) {
    if (engineIdle.value) {
      return {
        key: 'engine',
        title: '本机引擎',
        tone: 'muted',
        desc: '在线模式：本机引擎按需启动（默认吃云端算力，不常驻）。打开策略运行、回测等本机功能时会自动拉起。',
        actionLabel: '环境设置',
      }
    }
    return {
      key: 'engine',
      title: '本机引擎',
      tone: 'error',
      desc: engineError.value || '本机量化引擎未响应，策略与回测数据暂时不可用',
      actionLabel: '环境设置',
    }
  }
  const venvReady = choice.value?.venv_ready !== false
  const tone: Tone = health.value.ok && venvReady ? 'ok' : 'warn'
  return {
    key: 'engine',
    title: '本机引擎',
    tone,
    desc: tone === 'ok' ? '引擎已响应，可在本机跑策略与回测' : '引擎或依赖尚未就绪，先按下方检测项处理',
    items: [
      { label: 'Python 运行时', value: choice.value?.current_version || '未知', tone: choice.value?.current_version ? 'ok' : 'warn' },
      { label: '依赖环境', value: choice.value?.venv_ready ? '已就绪' : '待安装', tone: choice.value?.venv_ready ? 'ok' : 'warn' },
      { label: '引擎进程', value: health.value.ok ? '已响应' : '响应异常', tone: health.value.ok ? 'ok' : 'error' },
    ],
    actionLabel: '环境设置',
    note: '本机引擎只绑 127.0.0.1、零出网；安装包自带 Python 与离线依赖，通常无需手动配置',
  }
})

const marketCard = computed<EnvCard>(() => {
  const status = marketStatusText(health.value, engineError.value, false, engineIdle.value)
  return {
    key: 'market',
    title: '行情连接',
    tone: status.tone,
    desc: status.tip,
  }
})

const cards = computed<EnvCard[]>(() => [modelCard.value, engineCard.value, marketCard.value])

const notReadyTitles = computed(() =>
  cards.value.filter((c) => c.tone === 'warn' || c.tone === 'error').map((c) => c.title),
)

const bannerTone = computed<Tone>(() => (notReadyTitles.value.length === 0 ? 'ok' : 'warn'))
const bannerText = computed(() =>
  notReadyTitles.value.length === 0
    ? engineIdle.value
      ? '在线模式：云端能力可用；本机引擎按需启动，打开本机功能时自动拉起'
      : '环境就绪：可以开始写策略、跑回测'
    : `先处理：${notReadyTitles.value.join('、')}`,
)

const TONE_CLASS: Record<Tone, string> = {
  ok: 'card--ok',
  warn: 'card--warn',
  error: 'card--error',
  muted: 'card--muted',
}

function onAction(card: EnvCard) {
  if (card.key === 'model') emit('open-model')
  else if (card.key === 'engine') emit('open-env')
}
</script>

<template>
  <div class="env-cards">
    <div class="env-banner" :class="`banner--${bannerTone}`">
      <span class="banner-dot" />
      <span>{{ bannerText }}</span>
    </div>

    <div class="env-grid">
      <section v-for="card in cards" :key="card.key" class="env-card" :class="TONE_CLASS[card.tone]">
        <header class="card-head">
          <span class="card-title">{{ card.title }}</span>
          <span class="card-pill" :class="`pill--${card.tone}`">{{
            card.tone === 'ok' ? '就绪' : card.tone === 'error' ? '未连接' : card.tone === 'muted' ? '待启动' : '待处理'
          }}</span>
        </header>
        <p class="card-desc">{{ card.desc }}</p>

        <ul v-if="card.items?.length" class="card-items">
          <li v-for="item in card.items" :key="item.label">
            <span class="item-label">{{ item.label }}</span>
            <span class="item-value" :class="`pill--${item.tone}`">{{ item.value }}</span>
          </li>
        </ul>

        <p v-if="card.note" class="card-note">{{ card.note }}</p>

        <el-button
          v-if="card.actionLabel"
          size="small"
          :type="card.tone === 'ok' ? 'default' : 'primary'"
          :disabled="loading"
          @click="onAction(card)"
        >
          {{ card.actionLabel }}
        </el-button>
      </section>
    </div>
  </div>
</template>

<style scoped lang="scss">
.env-cards {
  display: flex;
  flex-direction: column;
  gap: 12px;
  margin-bottom: 18px;
}

.env-banner {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 10px 14px;
  border-radius: var(--kk-radius-md);
  font-size: var(--kk-font-size-body);
  border: 1px solid var(--kk-border-card);
  background: var(--kk-bg-card);

  .banner-dot {
    width: 8px;
    height: 8px;
    border-radius: 50%;
    flex: none;
  }

  &.banner--ok .banner-dot { background: var(--el-color-success); }
  &.banner--warn .banner-dot { background: var(--el-color-warning); }
  &.banner--error .banner-dot { background: var(--el-color-danger); }
}

.env-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
  gap: 12px;
}

.env-card {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 14px;
  background: var(--kk-bg-card);
  border: 1px solid var(--kk-border-card);
  border-radius: var(--kk-radius-md);
  border-left-width: 3px;
}

.card-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.card-title {
  font-size: var(--kk-font-size-dense-lg);
  font-weight: 600;
  color: var(--kk-text-primary);
}

.card-desc {
  margin: 0;
  font-size: var(--kk-font-size-sm);
  line-height: 1.6;
  color: var(--kk-text-secondary);
}

.card-items {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.card-items li {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: var(--kk-font-size-sm);
}

.item-label {
  color: var(--kk-text-muted);
}

.card-note {
  margin: 0;
  font-size: var(--kk-font-size-xs);
  line-height: 1.5;
  color: var(--kk-text-faint, var(--kk-text-muted));
}

.pill {
  font-size: var(--kk-font-size-xs);
  padding: 1px 8px;
  border-radius: var(--kk-radius-card-sm);
  border: 1px solid var(--kk-border-card);
}

.pill--ok { color: var(--el-color-success); border-color: var(--kk-a-green-400); }
.pill--warn { color: var(--el-color-warning); border-color: var(--kk-a-amber-400); }
.pill--error { color: var(--el-color-danger); border-color: var(--kk-a-red-400); }
.pill--muted { color: var(--kk-text-muted); }

.card--ok { border-left-color: var(--el-color-success); }
.card--warn { border-left-color: var(--el-color-warning); }
.card--error { border-left-color: var(--el-color-danger); }
.card--muted { border-left-color: var(--kk-border-card); }
</style>
