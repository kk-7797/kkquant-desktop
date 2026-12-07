<template>
  <el-dialog
    :model-value="modelValue"
    :title="mode === 'setup' ? '设置确认 PIN' : '输入确认 PIN'"
    width="380px"
    align-center
    :close-on-click-modal="false"
    @update:model-value="(v: boolean) => emit('update:modelValue', v)"
    @closed="challenge.stop()"
  >
    <div class="cpd">
      <p class="cpd-desc">
        {{ mode === 'setup'
          ? '首次确认需要设置 6 位数字 PIN，之后每次确认都要输入。'
          : '这是会让钱动的一步，需要 PIN + 一次性凭据。' }}
      </p>
      <p
        v-if="actionText"
        class="cpd-action"
      >
        {{ actionText }}
      </p>

      <el-input
        v-model="pin"
        maxlength="6"
        inputmode="numeric"
        show-password
        placeholder="6 位数字"
        class="cpd-input"
        @keyup.enter="submit"
      />

      <p class="cpd-meta">
        <template v-if="remain > 0">
          凭据剩余 <b>{{ remain }}</b> 秒（一次性，用完即废）
        </template>
        <template v-else-if="mode === 'verify'">
          正在获取凭据…
        </template>
        <template v-else>
          设置 PIN 后立即确认
        </template>
      </p>

      <p
        v-if="localError"
        class="cpd-error"
      >
        {{ localError }}
      </p>

      <div class="cpd-foot">
        <el-button
          text
          size="small"
          :disabled="refreshing"
          @click="challenge.refresh()"
        >
          重新获取
        </el-button>
      </div>
    </div>

    <template #footer>
      <el-button
        size="small"
        :disabled="busy"
        @click="emit('update:modelValue', false)"
      >
        取消
      </el-button>
      <el-button
        size="small"
        type="primary"
        :loading="busy"
        :disabled="pin.length !== 6 || remain <= 0 || refreshing"
        @click="submit"
      >
        确认
      </el-button>
    </template>
  </el-dialog>
</template>

<script setup lang="ts">
import { ref, watch, computed } from 'vue'
import { setLocalConfirmPin } from '@/api/modules/local'
import { useConfirmChallenge } from '@/composables/useConfirmChallenge'

const props = defineProps<{
  modelValue: boolean
  mode: 'setup' | 'verify'
  actionText?: string
  busy?: boolean
  /** 父组件提交失败时回填，展示在弹层里（弹层关闭后由父组件重新打开） */
  serverError?: string
}>()

const emit = defineEmits<{
  (e: 'update:modelValue', v: boolean): void
  (e: 'submit', payload: { nonce: string; pin: string }): void
}>()

const challenge = useConfirmChallenge()
/** 模板里直接用 remain（ref 在顶层绑定会被自动解包，challenge.remain 不会） */
const remain = challenge.remain
const pin = ref('')
const settingPin = ref(false)
const setupError = ref('')

const localError = computed(() => setupError.value || props.serverError || challenge.error.value)
const refreshing = computed(() => challenge.refreshing.value || settingPin.value)

watch(
  () => props.modelValue,
  (open) => {
    if (!open) {
      challenge.stop()
      return
    }
    pin.value = ''
    setupError.value = ''
    if (props.mode === 'verify') void challenge.refresh()
  }
)

async function submit() {
  if (pin.value.length !== 6 || props.busy) return
  setupError.value = ''
  if (props.mode === 'setup') {
    settingPin.value = true
    try {
      await setLocalConfirmPin(pin.value)
    } catch (e) {
      setupError.value = e instanceof Error ? e.message : String(e)
      settingPin.value = false
      return
    }
    settingPin.value = false
    await challenge.refresh()
  }
  if (!challenge.nonce.value || challenge.remain.value <= 0) {
    setupError.value = '确认凭据已失效，请点「重新获取」'
    return
  }
  emit('submit', { nonce: challenge.nonce.value, pin: pin.value })
}
</script>

<style scoped lang="scss">
.cpd-desc {
  margin: 0 0 6px;
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-muted);
  line-height: 1.6;
}

.cpd-action {
  margin: 0 0 10px;
  font-size: var(--kk-font-size-body);
  color: var(--kk-text-primary);
}

.cpd-input {
  :deep(input) {
    font-family: var(--kk-mono, ui-monospace, monospace);
    letter-spacing: 4px;
    font-size: var(--kk-font-size-lg);
  }
}

.cpd-meta {
  margin: 8px 0 0;
  font-size: var(--kk-font-size-xs);
  color: var(--kk-text-muted);
}

.cpd-meta b {
  color: var(--kk-accent, #d4a24c);
}

.cpd-error {
  margin: 8px 0 0;
  font-size: var(--kk-font-size-sm);
  color: var(--el-color-danger);
}

.cpd-foot {
  display: flex;
  justify-content: flex-end;
  margin-top: 6px;
}
</style>
