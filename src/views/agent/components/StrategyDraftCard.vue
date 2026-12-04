<script setup lang="ts">
// 一句话 → 策略草稿卡（W5-2 前端）。
// 三条规则要看得见：① 沙箱没过不给存；② 必填假设缺一项不给存（标的可留空 = 自动选股）；
// ③ 草稿不含的能力写在 notes 里，不让用户以为"AI 生成的策略一定有止损"。
import { computed, reactive, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import type { LocalDraft } from '@/api/modules/local'

const props = defineProps<{
  draft: LocalDraft
  /** 在线模式才允许保存后同步到云端 */
  canSyncToCloud?: boolean
}>()
const emit = defineEmits<{
  (e: 'save', payload: { name: string; assumptions: Record<string, string>; code?: string; syncToCloud?: boolean }): void
}>()

const name = ref(props.draft.name)
const showCode = ref(false)
const syncToCloud = ref(false)
const assumptions = reactive<Record<string, string>>({})

function sync(next: LocalDraft) {
  name.value = next.name
  for (const key of Object.keys(assumptions)) delete assumptions[key]
  for (const item of next.assumptions) assumptions[item.key] = item.value
}
sync(props.draft)
watch(() => props.draft, sync)

/** 只有标了 required 的假设才算"必须填"；标的留空是允许的（运行时自动选股）。 */
const requiredItems = computed(() => props.draft.assumptions.filter((a) => a.required))
const missingLabels = computed(() => requiredItems.value
  .filter((a) => !String(assumptions[a.key] ?? '').trim())
  .map((a) => a.label))

/**
 * 标签按本地输入推导，而不是后端快照：
 * 用户补齐后 draft.missing / a.source 仍是旧值，会出现"明明填了还标缺"。
 */
function sourceTag(a: LocalDraft['assumptions'][number]): { label: string; cls: string } {
  const val = String(assumptions[a.key] ?? '').trim()
  if (!val) return a.required
    ? { label: '缺', cls: 'missing' }
    : { label: '自动', cls: 'auto' }
  // 原本就空（缺）或用户改过原值 → 算"你填"；沿用推断值才算"推断"
  if (a.source === 'user' || !String(a.value ?? '').trim() || val !== String(a.value).trim()) {
    return { label: '你填', cls: 'user' }
  }
  return { label: '推断', cls: 'inferred' }
}

const sandboxFailed = computed(() => !props.draft.sandbox.passed)
const canSave = computed(() => !sandboxFailed.value && missingLabels.value.length === 0)

function onSave() {
  if (!canSave.value) {
    ElMessage.warning(sandboxFailed.value ? '沙箱没过，不能保存' : `请先填：${missingLabels.value.join('、')}`)
    return
  }
  emit('save', {
    name: name.value.trim() || props.draft.name,
    assumptions: { ...assumptions },
    syncToCloud: props.canSyncToCloud ? syncToCloud.value : false,
  })
}

const paramText = computed(() => Object.entries(props.draft.params)
  .map(([k, v]) => `${k}=${v}`).join('，') || '默认参数')

const intervalLabel = computed(() => {
  const key = props.draft.backtest.interval || 'day'
  return ({
    '5m': '5分钟', '15m': '15分钟', '30m': '30分钟',
    '60m': '60分钟', 'week': '周线', 'month': '月线', day: '日线',
  } as Record<string, string>)[key] || key
})
</script>

<template>
  <div class="draft-card">
    <div class="draft-head">
      <div class="draft-title">
        <span class="intent">{{ draft.intent_label }}</span>
        <span class="muted">{{ paramText }}</span>
      </div>
      <span class="sandbox" :class="draft.sandbox.passed ? 'ok' : 'bad'">
        {{ draft.sandbox.passed ? '沙箱通过' : '沙箱未通过' }}
      </span>
    </div>

    <div class="row">
      <span class="label">策略名</span>
      <input v-model="name" class="input" placeholder="给这份草稿起个名字" />
    </div>

    <div class="label">
      回测假设（{{ requiredItems.length }} 项必填；标的留空 = 自动选股，推断值请确认）
    </div>
    <div class="assumptions">
      <div v-for="a in draft.assumptions" :key="a.key" class="assumption">
        <span class="a-label">{{ a.label }}<i v-if="a.required" class="req">*</i></span>
        <input
          v-model="assumptions[a.key]"
          class="input"
          :placeholder="a.key === 'symbol' ? '留空 = 自动选股（全A成交额前 50）' : (a.hint || a.label)"
          :class="{ blank: a.required && !String(assumptions[a.key] ?? '').trim() }"
        />
        <span class="src" :class="sourceTag(a).cls">{{ sourceTag(a).label }}</span>
      </div>
    </div>

    <el-alert
      v-if="missingLabels.length"
      type="warning"
      :closable="false"
      show-icon
      :title="`还缺 ${missingLabels.length} 项假设（${missingLabels.join('、')}），补齐才能保存`"
    />

    <el-alert
      v-if="sandboxFailed"
      type="error"
      :closable="false"
      show-icon
      :title="`沙箱校验失败：${draft.sandbox.errors.join('；')}`"
    />

    <div v-if="draft.notes.length" class="notes">
      <div class="label">这份草稿没有做什么</div>
      <ul>
        <li v-for="n in draft.notes" :key="n">{{ n }}</li>
      </ul>
    </div>

    <div class="backtest-hint">
      回测准备：{{ draft.backtest.market }} · {{ draft.backtest.code }} · {{ intervalLabel }} · {{ draft.backtest.count }} 根 K 线
    </div>

    <div class="code-toggle" @click="showCode = !showCode">
      {{ showCode ? '收起代码' : '看生成的代码' }}
    </div>
    <pre v-if="showCode" class="code">{{ draft.code }}</pre>

    <div v-if="canSyncToCloud" class="sync-row">
      <el-checkbox v-model="syncToCloud">保存后同步到云端策略库</el-checkbox>
      <span class="muted">不勾选只保存在本机；同步后网页端也能看到</span>
    </div>

    <div class="foot">
      <span class="why">
        原始想法：{{ draft.explanation.split('原始想法：').pop() }}
      </span>
      <el-button type="primary" size="small" :disabled="!canSave" @click="onSave">保存草稿</el-button>
    </div>
  </div>
</template>

<style scoped lang="scss">
.draft-card {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 12px;
  background: var(--kk-bg-card);
  border: 1px solid var(--kk-border-card);
  border-radius: var(--kk-radius-md);
}

.draft-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.draft-title {
  display: flex;
  align-items: baseline;
  gap: 8px;
  min-width: 0;
}

.intent {
  font-size: 14px;
  font-weight: 600;
  color: var(--kk-text-primary);
}

.sandbox {
  flex: none;
  padding: 2px 8px;
  font-size: 12px;
  border-radius: 12px;

  &.ok {
    color: var(--kk-color-success, #12b76a);
    background: color-mix(in oklab, var(--kk-color-success, #12b76a) 12%, transparent);
  }

  &.bad {
    color: var(--kk-color-danger, #d92d20);
    background: color-mix(in oklab, var(--kk-color-danger, #d92d20) 12%, transparent);
  }
}

.row {
  display: flex;
  align-items: center;
  gap: 8px;
}

.label {
  font-size: 12px;
  color: var(--kk-text-tertiary);
}

.input {
  flex: 1;
  min-width: 0;
  padding: 5px 8px;
  font-size: 13px;
  color: var(--kk-text-primary);
  background: var(--kk-bg-page);
  border: 1px solid var(--kk-border-card);
  border-radius: var(--kk-radius-sm);
  outline: none;

  &:focus {
    border-color: var(--kk-color-primary);
  }

  &.blank {
    border-color: var(--kk-color-warning, #dc6803);
  }
}

.assumptions {
  display: grid;
  grid-template-columns: 1fr;
  gap: 6px;

  @media (min-width: 720px) {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

.assumption {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
}

.a-label {
  flex: none;
  width: 78px;
  font-size: 12px;
  color: var(--kk-text-secondary);
}

.req {
  color: var(--kk-color-danger, #d92d20);
  font-style: normal;
}

.src {
  flex: none;
  font-size: 11px;

  &.inferred { color: var(--kk-color-warning, #dc6803); }
  &.user { color: var(--kk-color-success, #12b76a); }
  &.missing { color: var(--kk-color-danger, #d92d20); }
  &.auto { color: var(--kk-color-primary); }
}

.notes {
  ul {
    margin: 4px 0 0;
    padding-left: 16px;
    font-size: 12px;
    color: var(--kk-text-secondary);
  }
}

.backtest-hint {
  font-size: 12px;
  color: var(--kk-text-tertiary);
}

.code-toggle {
  font-size: 12px;
  color: var(--kk-color-primary);
  cursor: pointer;
}

.code {
  max-height: 220px;
  margin: 0;
  padding: 10px;
  overflow: auto;
  font-size: 12px;
  line-height: 1.5;
  color: var(--kk-text-secondary);
  background: var(--kk-bg-page);
  border: 1px solid var(--kk-border-card);
  border-radius: var(--kk-radius-sm);
}

.sync-row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  padding: 8px 10px;
  border-radius: 8px;
  background: var(--kk-bg-subtle, rgba(64, 158, 255, 0.06));
}

.foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}

.why {
  overflow: hidden;
  font-size: 12px;
  color: var(--kk-text-muted);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.muted {
  font-size: 12px;
  color: var(--kk-text-tertiary);
}
</style>
