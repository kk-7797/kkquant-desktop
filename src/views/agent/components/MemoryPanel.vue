<!--
  长期记忆可视化（W3-4）：偏好 / 教训 / 事故教训。

  四条规则：
  1. 每条记忆必须把来源（source + source_type）和时间露出来——看不到来源的记忆不该被相信；
  2. 删除是两步：先点"删除"变成"确认删除？"，不弹模态框，误点也不会真删；
  3. 事故教训（incident）不可删除，按钮禁用并写明"永久留痕"，不能假装能删；
  4. 同一条记忆的"游客行 + 个人空间副本"（采纳后 all_owners 会同时返回）必须合并成一行显示，
     删除时按同一份签名把重复行一起删掉——否则删一次下一次刷新又冒出来，用户会以为没删掉。
-->
<template>
  <section class="mm">
    <header class="mm-head">
      <div>
        <h2>长期记忆</h2>
        <p class="mm-sub">
          Agent 记住的偏好与教训。删除后下一次查询记忆不会再返回它。
        </p>
      </div>
      <button class="mm-refresh" type="button" @click="load">重新读取</button>
    </header>

    <div v-if="error" class="mm-error">
      <strong>读取记忆失败</strong>
      <span>{{ error }}</span>
    </div>

    <div v-if="status" class="mm-status">{{ status }}</div>

    <div v-for="group in groups" :key="group.category" class="mm-group">
      <div class="mm-group-head">
        <span class="mm-group-title">{{ group.label }}</span>
        <span class="mm-group-count mono">{{ group.items.length }}</span>
      </div>
      <p v-if="!group.items.length && !error" class="mm-empty">
        {{ group.emptyText }}
      </p>
      <ul v-else class="mm-list">
        <li v-for="item in group.items" :key="item.id" class="mm-item">
          <div class="mm-item-main">
            <span class="mm-key mono">{{ item.key }}</span>
            <span class="mm-value">{{ item.value }}</span>
            <span v-if="item.expired" class="mm-tag">已过期</span>
            <span v-if="dupCount(item) > 1" class="mm-tag mm-dup">
              已合并 {{ dupCount(item) }} 条重复记录
            </span>
          </div>
          <div class="mm-item-meta">
            <span class="mm-src">{{ sourceText(item) }}</span>
            <span class="mm-time mono">{{ stamp(item.updated_at) }}</span>
          </div>
          <div class="mm-item-actions">
            <template v-if="item.category === 'incident'">
              <span class="mm-lock" title="事故教训永久留痕，不可删除">不可删除</span>
            </template>
            <template v-else-if="pending === item.id">
              <button class="mm-danger" type="button" @click="confirmDelete(item)">确认删除</button>
              <button class="mm-cancel" type="button" @click="pending = ''">取消</button>
            </template>
            <template v-else>
              <button class="mm-delete" type="button" @click="pending = item.id">删除</button>
            </template>
          </div>
        </li>
      </ul>
    </div>

    <p v-if="!items.length && !error && !loading" class="mm-empty-all">
      还没有任何长期记忆。Agent 在复盘里得出的偏好与教训会写在这里。
    </p>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import {
  deleteLocalMemory,
  listLocalMemory,
  type LocalMemory,
} from '@/api/modules/local'

const items = ref<LocalMemory[]>([])
const loading = ref(false)
const error = ref('')
const status = ref('')
const pending = ref('')
/** 签名 → 该逻辑记忆的全部物理行 id（游客行 + 个人空间副本） */
const idsBySignature = ref<Record<string, string[]>>({})

/**
 * 一条逻辑记忆的签名：内容 + 来源 + 时间都相同才算同一条。
 * 采纳（adopt）会把游客记忆复制进个人空间，但游客行还在；`all_owners=true`
 * 取数时两行都会回来，界面上就是同一条记忆重复两遍。
 */
function signature(m: LocalMemory): string {
  return [m.category, m.key, m.value, m.source, m.source_type, m.created_at, m.updated_at].join('|')
}

function dupCount(m: LocalMemory): number {
  return (idsBySignature.value[signature(m)] || []).length
}

/** 按签名去重：同一条记忆只留一行，同时记下需要一起删掉的物理行 id */
function dedupe(list: LocalMemory[]): LocalMemory[] {
  const seen = new Map<string, LocalMemory>()
  const index: Record<string, string[]> = {}
  for (const m of list) {
    const sig = signature(m)
    if (!seen.has(sig)) seen.set(sig, m)
    ;(index[sig] ||= []).push(m.id)
  }
  idsBySignature.value = index
  return [...seen.values()]
}

const SOURCE_LABELS: Record<string, string> = {
  advice: '来自建议',
  review: '来自复盘',
  incident: '来自事故',
  manual: '手动录入',
}

const groups = computed(() => [
  {
    category: 'preference',
    label: '偏好',
    emptyText: '还没有偏好条目。确认/拒绝建议时的取舍会被 Agent 记成偏好。',
    items: items.value.filter((m) => m.category === 'preference'),
  },
  {
    category: 'lesson',
    label: '教训',
    emptyText: '还没有教训条目。复盘结算出的结论会写到这里。',
    items: items.value.filter((m) => m.category === 'lesson'),
  },
  {
    category: 'incident',
    label: '事故教训（只读）',
    emptyText: '还没有事故记录。这条通道只在真实事故后写入，不允许手填。',
    items: items.value.filter((m) => m.category === 'incident'),
  },
])

function sourceText(item: LocalMemory): string {
  const label = SOURCE_LABELS[item.source_type] ?? item.source_type
  return `${label} · ${item.source}`
}

function stamp(iso: string): string {
  return iso.replace('T', ' ').slice(0, 16)
}

async function load() {
  loading.value = true
  error.value = ''
  try {
    const res = await listLocalMemory()
    items.value = dedupe(res.items)
  } catch (exc) {
    items.value = []
    idsBySignature.value = {}
    error.value = exc instanceof Error ? exc.message : String(exc)
  } finally {
    loading.value = false
  }
}

async function confirmDelete(item: LocalMemory) {
  pending.value = ''
  status.value = ''
  const ids = idsBySignature.value[signature(item)] || [item.id]
  try {
    // 同一份逻辑记忆的重复物理行必须一起删：只删一行，刷新后另一行还会出现
    for (const id of ids) await deleteLocalMemory(id)
    const sig = signature(item)
    items.value = items.value.filter((m) => signature(m) !== sig)
    status.value = ids.length > 1
      ? `已删除「${item.key}」及另外 ${ids.length - 1} 条重复记录。Agent 下一次查询记忆不会再返回这条。`
      : `已删除「${item.key}」。Agent 下一次查询记忆不会再返回这条。`
  } catch (exc) {
    // 409 = incident 不可删除；404 = 已被别处删掉。两者都要如实显示
    error.value = `删除「${item.key}」失败：${exc instanceof Error ? exc.message : String(exc)}`
  }
}

onMounted(() => {
  void load()
})
</script>

<style scoped lang="scss">
.mm {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.mm-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;

  h2 {
    margin: 0;
    font-size: var(--kk-font-size-md);
    font-weight: 650;
  }
}

.mm-sub {
  margin: 4px 0 0;
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-secondary);
  line-height: 1.6;
}

.mm-refresh {
  border: 1px solid var(--kk-border-control);
  background: transparent;
  color: var(--kk-text-secondary);
  border-radius: var(--kk-radius-control);
  padding: 4px 10px;
  font-size: var(--kk-font-size-sm);
  cursor: pointer;
  flex-shrink: 0;
}

.mm-error {
  border: 1px solid var(--kk-color-danger);
  background: color-mix(in srgb, var(--kk-color-danger) 8%, transparent);
  border-radius: var(--kk-radius-sm);
  padding: 8px 10px;
  font-size: var(--kk-font-size-sm);
  color: var(--kk-color-danger);
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.mm-status {
  font-size: var(--kk-font-size-sm);
  color: var(--kk-color-success);
  border: 1px solid var(--kk-color-success);
  border-radius: var(--kk-radius-sm);
  padding: 6px 10px;
}

.mm-group {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.mm-group-head {
  display: flex;
  align-items: baseline;
  gap: 6px;
  border-bottom: 1px solid var(--kk-border-highlight);
  padding-bottom: 4px;
}

.mm-group-title {
  font-size: var(--kk-font-size-body);
  font-weight: 600;
}

.mm-group-count {
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-secondary);
}

.mm-empty {
  margin: 0;
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-secondary);
  line-height: 1.6;
}

.mm-list {
  margin: 0;
  padding: 0;
  list-style: none;
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.mm-item {
  display: grid;
  grid-template-columns: 1fr auto;
  gap: 2px 10px;
  padding: 6px 0;
  border-bottom: 1px dashed var(--kk-border-highlight);
}

.mm-item-main {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 8px;
}

.mm-key {
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-secondary);
}

.mm-value {
  font-size: var(--kk-font-size-body);
}

.mm-tag {
  font-size: var(--kk-font-size-xs);
  color: var(--kk-color-warning, #d48806);
  border: 1px solid currentColor;
  border-radius: var(--kk-radius-control);
  padding: 0 6px;
}

.mm-dup {
  color: var(--kk-text-secondary);
}

.mm-item-meta {
  grid-column: 1;
  display: flex;
  gap: 10px;
  font-size: var(--kk-font-size-xs);
  color: var(--kk-text-secondary);
}

.mm-item-actions {
  grid-row: 1 / span 2;
  grid-column: 2;
  display: flex;
  align-items: center;
  gap: 6px;
}

.mm-delete,
.mm-cancel {
  border: 1px solid var(--kk-border-control);
  background: transparent;
  color: var(--kk-text-secondary);
  border-radius: var(--kk-radius-control);
  padding: 3px 9px;
  font-size: var(--kk-font-size-sm);
  cursor: pointer;
}

.mm-danger {
  border: 1px solid var(--kk-color-danger);
  background: transparent;
  color: var(--kk-color-danger);
  border-radius: var(--kk-radius-control);
  padding: 3px 9px;
  font-size: var(--kk-font-size-sm);
  cursor: pointer;
}

.mm-lock {
  font-size: var(--kk-font-size-xs);
  color: var(--kk-text-secondary);
  border: 1px dashed var(--kk-border-highlight);
  border-radius: var(--kk-radius-control);
  padding: 2px 8px;
}

.mm-empty-all {
  margin: 0;
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-secondary);
}

.mono {
  font-family: var(--kk-font-mono, ui-monospace, monospace);
}
</style>
