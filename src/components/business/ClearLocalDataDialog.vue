<template>
  <el-dialog
    v-model="visible"
    :title="step === 'warn' ? '清除本机全部数据' : '最后确认'"
    width="520px"
    align-center
    :close-on-click-modal="false"
    :close-on-press-escape="false"
    :show-close="false"
    class="clear-data-dialog"
  >
    <!-- 第一步：警告，说明影响范围 -->
    <div v-if="step === 'warn'" class="cd-step">
      <el-alert type="warning" :closable="false" show-icon class="cd-alert">
        <template #title>此操作将清除保存在本机的全部数据，且不可恢复。</template>
      </el-alert>

      <div class="cd-block">
        <div class="cd-block-title">将被清除：</div>
        <ul class="cd-list">
          <li>登录凭证与会话（需重新选择模式 / 重新登录）</li>
          <li>本地偏好、模型配置与界面布局（侧边栏、面板位置、主题等）</li>
          <li>本地缓存、引导与免打扰标记、本机设备标识</li>
          <li>策略与版本历史、回测记录、模拟盘账本</li>
          <li>建议台账、长期记忆、告警规则与本机配置</li>
        </ul>
      </div>

      <div class="cd-block">
        <div class="cd-block-title cd-block-title--keep">将保留：</div>
        <ul class="cd-list">
          <li>云端账号侧数据（云端保存的策略、账本等）不受影响</li>
          <li>本机行情仓与训练数据集不在本次清除范围</li>
        </ul>
      </div>
    </div>

    <!-- 第二步：复核，勾选知晓后才能确认 -->
    <div v-else class="cd-step">
      <el-alert type="error" :closable="false" show-icon class="cd-alert">
        <template #title>请再次确认：清除后无法撤销，相关本地数据需要重新登录后才能恢复。</template>
      </el-alert>

      <el-checkbox v-model="acknowledged" class="cd-ack">
        我已知晓上述后果，确认清除本机全部数据
      </el-checkbox>
    </div>

    <template #footer>
      <template v-if="step === 'warn'">
        <el-button plain @click="onCancel">取消</el-button>
        <el-button type="primary" @click="onNext">继续</el-button>
      </template>
      <template v-else>
        <el-button plain @click="onBack">上一步</el-button>
        <el-button type="danger" :disabled="!acknowledged" @click="onConfirm">确认清除</el-button>
      </template>
    </template>
  </el-dialog>
</template>

<script setup lang="ts">
import { ref } from 'vue'

type Step = 'warn' | 'confirm'

const visible = ref(false)
const step = ref<Step>('warn')
const acknowledged = ref(false)
let resolveFn: ((confirmed: boolean) => void) | null = null

/** 打开两步复核弹窗；resolve(true) 表示用户已在复核页勾选并确认，false 为取消。 */
function open(): Promise<boolean> {
  step.value = 'warn'
  acknowledged.value = false
  visible.value = true
  return new Promise((resolve) => {
    resolveFn = resolve
  })
}

function onNext() {
  step.value = 'confirm'
}

function onBack() {
  step.value = 'warn'
}

function finish(confirmed: boolean) {
  visible.value = false
  resolveFn?.(confirmed)
  resolveFn = null
}

function onCancel() {
  finish(false)
}

function onConfirm() {
  if (!acknowledged.value) return
  finish(true)
}

defineExpose({ open })
</script>

<style scoped lang="scss">
.clear-data-dialog {
  :deep(.el-dialog__body) {
    padding: 16px 20px;
  }
}

.cd-step {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.cd-alert {
  margin-bottom: 0;
}

.cd-block-title {
  margin-bottom: 6px;
  font-size: var(--kk-font-size-body);
  font-weight: 600;
  color: var(--kk-text-primary, var(--el-text-color-primary));

  &--keep {
    color: var(--el-color-success);
  }
}

.cd-list {
  margin: 0;
  padding-left: 18px;
  line-height: 1.8;
  color: var(--kk-text-secondary, var(--el-text-color-secondary));

  li {
    margin: 2px 0;
  }
}

.cd-ack {
  margin-left: 2px;
  white-space: normal;
  align-items: flex-start;
}
</style>
