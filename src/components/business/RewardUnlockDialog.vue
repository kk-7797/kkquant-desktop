<script setup lang="ts">
// 打赏解锁弹窗：输入兑换码 → 引擎校验 → 解锁实盘 / 风控强平。
import { computed, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import type { RewardFeature } from '@/api/modules/local'
import { REWARD_FEATURE_META, redeemRewardCode } from '@/config/rewards'

const props = defineProps<{
  modelValue: boolean
  feature: RewardFeature
}>()

const emit = defineEmits<{
  (e: 'update:modelValue', value: boolean): void
  (e: 'unlocked', feature: RewardFeature): void
}>()

const visible = computed({
  get: () => props.modelValue,
  set: (v: boolean) => emit('update:modelValue', v)
})

const meta = computed(() => REWARD_FEATURE_META[props.feature])
const code = ref('')
const submitting = ref(false)

watch(visible, (v) => {
  if (v) code.value = ''
})

async function submit() {
  if (!code.value.trim()) {
    ElMessage.warning('请输入兑换码')
    return
  }
  submitting.value = true
  try {
    const status = await redeemRewardCode(code.value)
    if (!status.unlocked[props.feature]) {
      ElMessage.warning('兑换码有效，但不包含该功能，请确认兑换码类型')
      return
    }
    ElMessage.success(`${meta.value.name}已解锁`)
    emit('unlocked', props.feature)
    visible.value = false
  } catch (e) {
    ElMessage.error((e as Error)?.message || '兑换失败')
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <el-dialog v-model="visible" :title="`打赏解锁 · ${meta.name}`" width="440px">
    <div class="reward-body">
      <p class="reason">{{ meta.reason }}</p>
      <p class="benefit">{{ meta.benefit }}</p>
      <p class="hint">
        打赏后作者会发放兑换码；单机模式无需登录，兑换码在本机校验并保存。
      </p>
      <el-input
        v-model="code"
        placeholder="输入兑换码"
        clearable
        @keyup.enter="submit"
      />
    </div>
    <template #footer>
      <el-button @click="visible = false">稍后再说</el-button>
      <el-button type="primary" :loading="submitting" @click="submit">兑换解锁</el-button>
    </template>
  </el-dialog>
</template>

<style scoped lang="scss">
.reward-body {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.reason {
  margin: 0;
  color: var(--el-text-color-primary);
  font-size: 13px;
}

.benefit {
  margin: 0;
  color: var(--el-color-success);
  font-size: 12px;
}

.hint {
  margin: 0 0 6px;
  color: var(--el-text-color-secondary);
  font-size: 12px;
  line-height: 1.6;
}
</style>
