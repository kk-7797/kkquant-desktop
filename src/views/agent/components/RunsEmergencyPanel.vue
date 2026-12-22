<template>
  <section class="emergency">
    <div class="emergency-head">
      <div>
        <b>紧急处置</b>
        <span class="emergency-sub">直接作用于本机执行通道；冷却与幂等由引擎侧兜底</span>
      </div>
      <span class="emergency-channel">{{ emergencyChannelText }}</span>
    </div>
    <div class="emergency-actions">
      <el-button size="small" type="danger" :loading="emergencyBusy === 'stop'" @click="onEmergency('stop')">
        一键全停
      </el-button>
      <el-button
        size="small"
        type="danger"
        plain
        :loading="emergencyBusy === 'close'"
        @click="onEmergency('close')"
      >
        一键全平
      </el-button>
      <el-button
        size="small"
        type="warning"
        plain
        :loading="emergencyBusy === 'cancel'"
        @click="onEmergency('cancel')"
      >
        全部撤单
      </el-button>
      <el-button
        size="small"
        type="warning"
        plain
        :loading="emergencyBusy === 'tighten'"
        @click="onEmergency('tighten')"
      >
        收紧风控
      </el-button>
    </div>
    <el-alert
      v-if="emergencyError"
      type="error"
      :closable="false"
      show-icon
      :title="emergencyError"
      class="note"
    />
    <pre v-if="emergencyResult" class="emergency-result">{{ JSON.stringify(emergencyResult, null, 2) }}</pre>
    <div v-if="emergencyAudit.length" class="emergency-audit">
      <span class="emergency-audit-title">最近审计</span>
      <span v-for="(e, i) in emergencyAudit.slice(0, 3)" :key="i" class="emergency-audit-row">
        {{ e.at || '—' }} · {{ e.action || '—' }}
      </span>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import {
  emergencyAllClose,
  emergencyAllStop,
  emergencyCancel,
  emergencyTighten,
  getEmergencyAudit,
  type LocalEmergencyAuditEntry,
  type LocalRun,
} from '@/api/modules/local'
import { channelLabelText } from '@/utils/channel-label'

const props = defineProps<{
  runs: LocalRun[]
  formMode: 'sim' | 'live'
  formChannel: string
}>()

// --- 风控应急 ---------------------------------------------------------------
// 四个动作都直接作用于本机执行通道，前端只做二次确认；冷却与幂等由引擎侧兜底。

const emergencyBusy = ref<'' | 'stop' | 'close' | 'cancel' | 'tighten'>('')
const emergencyAudit = ref<LocalEmergencyAuditEntry[]>([])
const emergencyResult = ref<Record<string, unknown> | null>(null)
const emergencyError = ref('')

async function loadAudit() {
  try {
    emergencyAudit.value = (await getEmergencyAudit()).log ?? []
  } catch {
    emergencyAudit.value = []
  }
}

const EMERGENCY_META = {
  stop: {
    title: '一键全停',
    text: '停止当前本机全部运行实例。已提交的委托不会自动撤回，需要撤单请单独执行「全部撤单」。',
    button: '全部停止',
  },
  close: {
    title: '一键全平',
    text: '卖出当前通道下全部持仓。取不到最新价的标的会被跳过，绝不按猜测价格下单。',
    button: '执行全平',
  },
  cancel: {
    title: '全部撤单',
    text: '撤销当前通道下全部未成交委托。已成交部分不受影响。',
    button: '执行撤单',
  },
  tighten: {
    title: '收紧风控',
    text: '把本机风控阈值收紧到保守档，减少后续新开仓。不会主动平掉已有持仓。',
    button: '收紧风控',
  },
} as const

/**
 * 应急动作要作用在「真正在跑实盘的那个通道」上：优先取运行中实盘实例的通道，
 * 没有运行中的就退回表单当前选中的实盘通道，全都没有才按 kktrade 兜底。
 * 之前这里写死 fqgate，跑 guling 实盘时点全平会打到错误的通道。
 */
const emergencyChannels = computed<string[]>(() => {
  const live = props.runs.filter((r) => r.mode === 'live' && r.status === 'running')
  const used = [...new Set(live.map((r) => r.channel).filter((c): c is string => Boolean(c)))]
  if (used.length) return used
  if (props.formMode === 'live' && props.formChannel) return [props.formChannel]
  return ['kktrade']
})

const emergencyChannelText = computed(() => {
  const list = emergencyChannels.value.map((c) => channelLabelText(c)).join('、')
  return `通道 ${list}`
})

async function onEmergency(kind: keyof typeof EMERGENCY_META) {
  const meta = EMERGENCY_META[kind]
  const isChannelAction = kind === 'close' || kind === 'cancel'
  const confirmText = isChannelAction
    ? `${meta.text}\n\n将作用于：${emergencyChannelText.value}。`
    : meta.text
  try {
    if (kind === 'close') {
      await ElMessageBox.prompt(
        `${confirmText}\n\n如确认执行，请输入「确认」。`,
        meta.title,
        {
          type: 'warning',
          confirmButtonText: meta.button,
          cancelButtonText: '取消',
          inputPattern: /^确认$/,
          inputErrorMessage: '请输入「确认」两个字',
        }
      )
    } else {
      await ElMessageBox.confirm(confirmText, meta.title, {
        type: 'warning',
        confirmButtonText: meta.button,
        cancelButtonText: '取消',
      })
    }
  } catch {
    return
  }
  emergencyBusy.value = kind
  emergencyError.value = ''
  try {
    let result: Record<string, unknown>
    if (kind === 'stop') {
      result = await emergencyAllStop()
    } else if (kind === 'tighten') {
      result = await emergencyTighten()
    } else {
      // 多个通道同时有实盘在跑时逐个执行，结果按通道归拢，别只报最后一笔
      const byChannel: Record<string, unknown> = {}
      const errors: string[] = []
      for (const ch of emergencyChannels.value) {
        try {
          byChannel[ch] =
            kind === 'close' ? await emergencyAllClose(ch) : await emergencyCancel(ch)
          byChannel[`${ch}__ok`] = true
        } catch (e) {
          byChannel[`${ch}__error`] = (e as Error)?.message || '执行失败'
          errors.push(`${channelLabelText(ch)}：${byChannel[`${ch}__error`]}`)
        }
      }
      result = byChannel
      if (errors.length && errors.length === emergencyChannels.value.length) {
        throw new Error(errors.join('；'))
      }
      if (errors.length) emergencyError.value = errors.join('；')
    }
    emergencyResult.value = result
    ElMessage.success(`${meta.title}已执行`)
    await loadAudit()
  } catch (e) {
    emergencyError.value = (e as Error)?.message || '执行失败'
    ElMessage.error(`${meta.title}失败：${emergencyError.value}`)
  } finally {
    emergencyBusy.value = ''
  }
}

onMounted(() => {
  void loadAudit()
})
</script>

<style scoped lang="scss">
.emergency {
  margin: 0 0 12px;
  padding: 10px 12px;
  border: 1px solid var(--el-color-danger-light-5);
  border-radius: var(--kk-radius-control);
  background: var(--el-color-danger-light-9);
}

.emergency-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 10px;

  b {
    color: var(--el-color-danger);
    font-size: var(--kk-font-size-body);
  }
}

.emergency-sub {
  margin-left: 8px;
  color: var(--el-text-color-secondary);
  font-size: var(--kk-font-size-xs);
}

.emergency-channel {
  color: var(--el-text-color-secondary);
  font-size: var(--kk-font-size-xs);
  font-family: var(--kk-font-mono);
}

.emergency-actions {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
  margin-top: 8px;
}

.emergency-result {
  margin: 8px 0 0;
  padding: 8px;
  max-height: 140px;
  overflow: auto;
  border-radius: var(--kk-radius-xs);
  background: var(--el-fill-color-blank);
  font-size: var(--kk-font-size-xs);
  color: var(--el-text-color-regular);
}

.emergency-audit {
  display: flex;
  flex-direction: column;
  gap: 2px;
  margin-top: 8px;
  font-size: var(--kk-font-size-xs);
  color: var(--el-text-color-secondary);
}

.emergency-audit-title {
  font-weight: 600;
}
</style>