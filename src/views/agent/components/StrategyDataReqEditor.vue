<script setup lang="ts">
/**
 * 策略「数据需求」展示与编辑（KKQ-IMP-DATA-002 P1/P2）。
 *
 * 之所以抽成独立组件：之前这套界面只在 `StrategyLocalPanel.vue` 里，而那个组件已经
 * 没有页面挂载（策略列表/运行页各自实现），用户实际看不到也改不了契约。这里做成
 * 可复用小卡片，挂到「策略详情」和「启动运行」两个真实入口上。
 */
import { computed, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { updateStrategyDataRequirements } from '@/api/modules/data-capability'
import { useCapabilitySummary } from '@/composables/useCapabilitySummary'
import {
  READY_CAPABILITY_IDS,
  capabilityLabel,
  isCapabilityMissing
} from '@/utils/capability-labels'
import type { LocalStrategy } from '@/api/modules/local'

const props = defineProps<{
  strategy: LocalStrategy | null
  /** 嵌在启动弹窗里时用紧凑排版 */
  compact?: boolean
}>()

const emit = defineEmits<{
  (e: 'saved', payload: { required: string[]; optional: string[] }): void
}>()

const { capabilities, ensure, statusOf } = useCapabilitySummary()

type ReqLevel = 'none' | 'optional' | 'required'

const editing = ref(false)
const saving = ref(false)
const draft = reactive<Record<string, ReqLevel>>({})

const requiredIds = computed<string[]>(() => {
  const m = (props.strategy?.data_requirements || {}) as { required?: unknown }
  const list = Array.isArray(m.required) ? m.required.map(String) : []
  // 存量策略没声明契约时，运行时实际只投递日线；界面按真实口径展示
  return list.length ? list : ['bar.daily']
})

const optionalIds = computed<string[]>(() => {
  const m = (props.strategy?.data_requirements || {}) as { optional?: unknown }
  return Array.isArray(m.optional) ? m.optional.map(String) : []
})

const note = computed(() => {
  const m = (props.strategy?.data_requirements || {}) as {
    inferred?: boolean
    historyBars?: number
    adjust?: string
  }
  if (!m || !Object.keys(m).length) return ''
  const parts: string[] = []
  if (m.inferred) parts.push('按存量策略推断')
  if (m.historyBars) parts.push(`至少 ${m.historyBars} 根日线`)
  if (m.adjust && m.adjust !== 'none') parts.push(`复权 ${m.adjust}`)
  return parts.join(' · ')
})

/** 优先用引擎词表（带中文名）；引擎没起来时退回本地静态表，保证编辑器可开 */
const editableCaps = computed<Array<{ id: string; label: string }>>(() => {
  const fromApi = capabilities.value.filter((cap) => !cap.planned)
  const list = fromApi.length
    ? fromApi.map((cap) => ({ id: cap.id, label: cap.label }))
    : READY_CAPABILITY_IDS.map((id) => ({ id, label: capabilityLabel(id) }))
  // 策略契约里可能已经写着「规划中/未进矩阵」的能力：必须带进编辑器，
  // 否则保存一次就会把这些 required/optional 静默删掉。
  const known = new Set(list.map((cap) => cap.id))
  for (const id of [...requiredIds.value, ...optionalIds.value]) {
    if (known.has(id)) continue
    list.push({ id, label: capabilityLabel(id) })
    known.add(id)
  }
  return list
})

const RUNTIME_CAPABILITY_IDS = new Set([
  'bar.daily', 'limit.pool', 'profile.security', 'universe.cn'
])

const warn = computed(() => {
  if (!editing.value) return ''
  const extra = Object.entries(draft)
    .filter(([id, level]) => level === 'required' && !RUNTIME_CAPABILITY_IDS.has(id))
    .map(([id]) => capabilityLabel(id))
  if (!extra.length) return ''
  return `当前运行时只投递日线、涨停池、证券画像和 A 股目录：保存后回测/启动会被拦下（DATA_RUNTIME_UNSUPPORTED），建议把「${extra.join('、')}」改为可选。`
})

function statusText(id: string): string {
  const status = statusOf(id)
  if (!status) return '未探测'
  const map: Record<string, string> = {
    ok: '可用',
    degraded: '不稳定',
    absent: '未启动',
    auth: '未登录',
    unsupported: '该源不支持',
    timeout: '超时',
    empty: '无数据',
    error: '异常',
    unknown: '未探测',
    planned: '规划中',
    unconfigured: '无来源'
  }
  return map[status] || status
}

function openEditor() {
  if (!props.strategy) return
  for (const key of Object.keys(draft)) delete draft[key]
  for (const cap of editableCaps.value) {
    draft[cap.id] = requiredIds.value.includes(cap.id)
      ? 'required'
      : optionalIds.value.includes(cap.id)
        ? 'optional'
        : 'none'
  }
  draft['bar.daily'] = 'required'
  editing.value = true
  void ensure()
}

async function save() {
  if (!props.strategy) return
  saving.value = true
  try {
    const required = Object.entries(draft)
      .filter(([, level]) => level === 'required')
      .map(([id]) => id)
    const optional = Object.entries(draft)
      .filter(([, level]) => level === 'optional')
      .map(([id]) => id)
    const manifest = { ...(props.strategy.data_requirements || {}), required, optional }
    const res = await updateStrategyDataRequirements(props.strategy.id, manifest as Record<string, unknown>)
    editing.value = false
    const summary = res.dataCheck?.summary || '已保存'
    if (res.dataCheck?.blocked) ElMessage.warning(`已保存，但门禁会拦下：${summary}`)
    else ElMessage.success(`数据需求已保存：${summary}`)
    emit('saved', { required, optional })
  } catch (e) {
    ElMessage.error(`保存数据需求失败：${(e as Error)?.message || '接口异常'}`)
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <section class="sdr" :class="{ 'is-compact': compact }">
    <div class="sdr-head">
      <span class="sdr-title">数据需求</span>
      <span v-if="note" class="sdr-note">{{ note }}</span>
      <el-button link type="primary" size="small" :disabled="!strategy" @click="openEditor">
        {{ editing ? '编辑中' : '编辑' }}
      </el-button>
    </div>
    <div class="sdr-tags">
      <el-tag
        v-for="c in requiredIds"
        :key="`r-${c}`"
        size="small"
        effect="plain"
        :type="isCapabilityMissing(statusOf(c)) ? 'danger' : 'primary'"
        :title="statusText(c)"
      >
        {{ capabilityLabel(c) }}
      </el-tag>
      <el-tag
        v-for="c in optionalIds"
        :key="`o-${c}`"
        size="small"
        effect="plain"
        type="info"
        :title="statusText(c)"
      >
        可选 {{ capabilityLabel(c) }}
      </el-tag>
    </div>
    <div v-if="!requiredIds.length && !optionalIds.length" class="sdr-empty">尚未声明数据需求</div>

    <el-dialog v-model="editing" title="编辑数据需求" width="560px" append-to-body>
      <div class="req-editor">
        <div v-for="cap in editableCaps" :key="cap.id" class="req-editor-row">
          <span class="req-name">
            {{ cap.label }}
            <em class="req-status" :class="{ 'is-missing': isCapabilityMissing(statusOf(cap.id)) }">
              {{ statusText(cap.id) }}
            </em>
          </span>
          <el-radio-group v-model="draft[cap.id]" size="small" :disabled="cap.id === 'bar.daily'">
            <el-radio-button value="none">不需要</el-radio-button>
            <el-radio-button value="optional">可选</el-radio-button>
            <el-radio-button value="required">必需</el-radio-button>
          </el-radio-group>
        </div>
        <p v-if="warn" class="req-warn">{{ warn }}</p>
      </div>
      <template #footer>
        <el-button @click="editing = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="save">保存</el-button>
      </template>
    </el-dialog>
  </section>
</template>

<style scoped>
.sdr {
  padding: 10px 12px;
  margin: 8px 0;
  border: 1px solid var(--kk-border);
  border-radius: var(--kk-radius-md);
  background: color-mix(in srgb, var(--kk-bg-card, #14110c) 82%, transparent);
}
.sdr.is-compact { padding: 8px 10px; margin: 6px 0; }
.sdr-head { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.sdr-title { font-size: var(--kk-font-size-sm); color: var(--kk-text-secondary); }
.sdr-note { font-size: var(--kk-font-size-xs); color: var(--kk-text-muted); }
.sdr-tags { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 6px; }
.sdr-empty { margin-top: 4px; font-size: var(--kk-font-size-sm); color: var(--kk-text-muted); }
.req-editor { max-height: 46vh; overflow: auto; }
.req-editor-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 6px 2px;
  border-bottom: 1px dashed var(--kk-border);
}
.req-name { font-size: var(--kk-font-size-body); color: var(--kk-text-primary); }
.req-status { margin-left: 6px; font-size: var(--kk-font-size-xs); font-style: normal; color: var(--kk-text-muted); }
.req-status.is-missing { color: var(--kk-danger, #ef4444); }
.req-warn {
  margin: 10px 0 0;
  padding: 8px 10px;
  font-size: var(--kk-font-size-sm);
  line-height: 1.5;
  color: var(--kk-warning, #f59e0b);
  border: 1px solid color-mix(in srgb, #f59e0b 35%, transparent);
  border-radius: var(--kk-radius-sm, 6px);
}
</style>
