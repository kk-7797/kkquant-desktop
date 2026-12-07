<script setup lang="ts">
// 版本 diff 卡（W5-3）：旧/新参数逐项对照，能给每一项单独回滚。
// 两件事不能在界面上含糊：
// ① 没有模板来源时不许逐项回滚（会把参数和代码改岔）——显示原因，只留整版回滚；
// ② 代码行级差异要能看，用户判断"只改了数字"还是"逻辑变了"。
import { computed, ref, watch } from 'vue'
import type { LocalDiffItem, LocalVersionDiff } from '@/api/modules/local'

const props = defineProps<{ diff: LocalVersionDiff }>()
const emit = defineEmits<{
  (e: 'rollback', keys: string[]): void
  (e: 'rollback-all'): void
}>()

const picked = ref<string[]>([])
watch(() => props.diff, () => { picked.value = [] })

const paramRows = computed(() => props.diff.params.filter((r) => r.group === 'params'))
const assumptionRows = computed(() => props.diff.params.filter((r) => r.group === 'assumptions'))
const metaRows = computed(() => props.diff.params.filter((r) => r.group === 'meta'))
const changedRows = computed(() => props.diff.params.filter((r) => r.changed))

function toggle(row: LocalDiffItem, checked: boolean) {
  if (!checked) {
    picked.value = picked.value.filter((k) => k !== row.key)
    return
  }
  if (!picked.value.includes(row.key)) picked.value = [...picked.value, row.key]
}

const canPick = computed(() => props.diff.restorable)
const showText = (v: unknown) => (v === null || v === undefined || v === '' ? '—' : String(v))
</script>

<template>
  <div class="diff-card">
    <div class="head">
      <span class="ver">v{{ diff.from_version }} → v{{ diff.to_version }}</span>
      <span class="muted">{{ diff.changed_count }} 项不同{{ diff.code_changed ? '，代码也变了' : '，代码未变' }}</span>
    </div>

    <el-alert
      v-if="!diff.restorable"
      type="warning"
      :closable="false"
      show-icon
      :title="diff.restorable_reason"
    />

    <div class="group">
      <div class="label">参数</div>
      <div v-for="row in paramRows" :key="row.key" class="line" :class="{ changed: row.changed }">
        <input
          v-if="canPick && row.changed"
          type="checkbox"
          :checked="picked.includes(row.key)"
          @change="toggle(row, ($event.target as HTMLInputElement).checked)"
        />
        <span v-else class="pad" />
        <span class="key">{{ row.label }}</span>
        <span class="val old">{{ showText(row.old) }}</span>
        <span class="arrow">→</span>
        <span class="val new">{{ showText(row.new) }}</span>
      </div>
      <div v-if="!paramRows.length" class="muted">两版参数完全相同</div>
    </div>

    <div class="group">
      <div class="label">回测假设</div>
      <div v-for="row in assumptionRows" :key="row.key" class="line" :class="{ changed: row.changed }">
        <input
          v-if="canPick && row.changed"
          type="checkbox"
          :checked="picked.includes(row.key)"
          @change="toggle(row, ($event.target as HTMLInputElement).checked)"
        />
        <span v-else class="pad" />
        <span class="key">{{ row.label }}</span>
        <span class="val old">{{ showText(row.old) }}</span>
        <span class="arrow">→</span>
        <span class="val new">{{ showText(row.new) }}</span>
      </div>
    </div>

    <div v-for="row in metaRows" :key="row.key" class="group meta">
      <span class="label">{{ row.label }}</span>
      <span class="val">{{ showText(row.old) }} → {{ showText(row.new) }}</span>
    </div>

    <div v-if="diff.code_changed" class="group">
      <div class="label">代码差异{{ diff.code_truncated ? '（已截断）' : '' }}</div>
      <pre class="code"><span
        v-for="(l, i) in diff.code_lines"
        :key="i"
        class="cl"
        :class="l.kind === '+' ? 'add' : l.kind === '-' ? 'del' : 'ctx'"
      >{{ l.kind === ' ' ? '' : l.kind }}{{ l.text }}
</span></pre>
    </div>

    <div class="foot">
      <span class="muted">已选 {{ picked.length }} 项</span>
      <div class="actions">
        <el-button size="small" :disabled="!canPick || !picked.length" @click="emit('rollback', picked)">
          回滚选中项
        </el-button>
        <el-button size="small" type="warning" @click="emit('rollback-all')">整版回滚</el-button>
      </div>
    </div>
  </div>
</template>

<style scoped lang="scss">
.diff-card {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 12px;
  background: var(--kk-bg-card);
  border: 1px solid var(--kk-border-card);
  border-radius: var(--kk-radius-md);
}

.head {
  display: flex;
  align-items: baseline;
  gap: 10px;
}

.ver {
  font-size: var(--kk-font-size-body);
  font-weight: 600;
  color: var(--kk-text-primary);
}

.group {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.label {
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-tertiary);
}

.line {
  display: grid;
  grid-template-columns: 18px minmax(64px, 96px) minmax(0, 1fr) 16px minmax(0, 1fr);
  align-items: center;
  gap: 6px;
  padding: 3px 4px;
  font-size: var(--kk-font-size-sm);
  border-radius: var(--kk-radius-sm);

  &.changed {
    background: color-mix(in oklab, var(--kk-color-primary) 8%, transparent);
  }
}

.pad {
  display: block;
}

.key {
  color: var(--kk-text-secondary);
}

.val {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.old {
  color: var(--kk-text-muted);
} 

.new {
  color: var(--kk-text-primary);
}

.arrow {
  color: var(--kk-text-muted);
}

.meta {
  flex-direction: row;
  gap: 8px;
  font-size: var(--kk-font-size-sm);
}

.code {
  max-height: 240px;
  margin: 0;
  padding: 10px;
  overflow: auto;
  font-size: var(--kk-font-size-sm);
  line-height: 1.5;
  background: var(--kk-bg-page);
  border: 1px solid var(--kk-border-card);
  border-radius: var(--kk-radius-sm);
}

.cl {
  display: block;
  white-space: pre-wrap;
  word-break: break-word;

  &.add { color: var(--kk-color-success, #12b76a); }
  &.del { color: var(--kk-color-danger, #d92d20); }
  &.ctx { color: var(--kk-text-muted); }
}

.foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.actions {
  display: flex;
  gap: 8px;
}

.muted {
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-muted);
}
</style>
