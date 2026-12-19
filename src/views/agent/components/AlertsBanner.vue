<!-- P0 告警横幅（B3-4-1 1b）：打断视线，不进网格；确认/去处理经事件上交父层，告警轮询与过滤口径不迁移。 -->
<template>
  <div v-if="alerts.length" class="wb-p0">
    <span class="wb-p0-tag">P0</span>
    <span class="wb-p0-msg">{{ alerts[0].message }}</span>
    <span
      v-if="(alerts[0].repeat_count || 1) > 1"
      class="wb-p0-more"
    >
      同规则重复 {{ alerts[0].repeat_count }} 次
    </span>
    <span v-else-if="alerts.length > 1" class="wb-p0-more">
      +{{ alerts.length - 1 }}
    </span>
    <span v-if="notifyState === 'denied'" class="wb-p0-note">桌面通知被拒</span>
    <button
      class="wb-p0-btn primary"
      type="button"
      @click="emit('gotoAlerts')"
    >
      去处理
    </button>
    <button
      class="wb-p0-btn"
      type="button"
      @click="emit('ack', alerts[0])"
    >
      确认
    </button>
  </div>
  <p v-else-if="error" class="wb-note error">
    P0 告警读取失败：{{ error }}
  </p>
  <p v-else-if="hidingRecovered" class="wb-note">
    有 {{ totalCount }} 条行情告警已恢复（行情现在可用），已从首屏收起；记录保留在告警中心。
  </p>
</template>

<script setup lang="ts">
import type { LocalAlert } from '@/api/modules/local'
import type { NotifyResult } from '@/utils/desktop-notify'

defineProps<{
  /** 横幅可见告警（父层按实时行情状态过滤后传入） */
  alerts: LocalAlert[]
  /** 告警总数（含已被收起的恢复项，用于已恢复提示文案） */
  totalCount: number
  notifyState: NotifyResult | 'unknown'
  error: string
  hidingRecovered: boolean
}>()

const emit = defineEmits<{
  /** 跳转告警中心 */
  gotoAlerts: []
  /** 确认一条 P0 告警 */
  ack: [alert: LocalAlert]
}>()
</script>

<style scoped lang="scss">
.wb-p0 {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  border: 1px solid var(--kk-color-danger);
  background: color-mix(in srgb, var(--kk-color-danger) 10%, transparent);
  border-radius: var(--kk-radius-sm);
  padding: 8px 12px;
}

.wb-p0-tag {
  font-size: var(--kk-font-size-xs);
  font-weight: 700;
  color: var(--kk-color-danger);
  border: 1px solid currentColor;
  border-radius: var(--kk-radius-xs);
  padding: 0 5px;
}

.wb-p0-msg {
  flex: 1;
  min-width: 180px;
  font-size: var(--kk-font-size-body);
  color: var(--kk-text-primary);
}

.wb-p0-more {
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-secondary);
}

.wb-p0-note {
  font-size: var(--kk-font-size-xs);
  color: var(--kk-color-warning);
}

.wb-p0-btn {
  border: 1px solid var(--kk-border-control);
  background: transparent;
  color: var(--kk-text-primary);
  border-radius: var(--kk-radius-control);
  padding: 3px 10px;
  font-size: var(--kk-font-size-sm);
  cursor: pointer;

  &.primary {
    border-color: var(--kk-color-danger);
    color: var(--kk-color-danger);
  }
}

.wb-note {
  margin: 8px 0 0;
  font-size: var(--kk-font-size-sm);
  line-height: 1.6;
  color: var(--kk-text-muted);
}
</style>
