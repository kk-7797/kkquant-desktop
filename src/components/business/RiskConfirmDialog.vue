<template>
  <el-dialog
    v-model="visible"
    title="风险声明"
    width="520px"
    :close-on-click-modal="false"
    :close-on-press-escape="false"
    :show-close="false"
    align-center
    class="risk-dialog"
  >
    <div class="risk-content">
      <el-alert type="warning" :closable="false" show-icon class="risk-alert">
        <template #title>请仔细阅读以下风险声明</template>
      </el-alert>
      <div class="risk-text">
        <p>本软件（KKQuant）为量化交易辅助工具，使用本软件进行实盘交易存在以下风险：</p>
        <ol>
          <li><strong>市场风险</strong>：金融市场交易存在亏损风险，历史回测表现不代表未来收益。</li>
          <li><strong>技术风险</strong>：软件可能存在 Bug 或故障，可能导致交易指令执行异常。</li>
          <li><strong>网络风险</strong>：网络中断可能导致订单无法及时提交或撤销。</li>
          <li><strong>配置风险</strong>：策略参数配置不当可能导致意外亏损。</li>
        </ol>
        <p>点击"我已知晓并同意"即表示您已充分理解并自愿承担上述风险。</p>
      </div>
    </div>
    <template #footer>
      <el-button type="danger" plain @click="onDecline">不同意，退出</el-button>
      <el-button type="primary" @click="onAccept">我已知晓并同意</el-button>
    </template>
  </el-dialog>
</template>

<script setup lang="ts">
import { ref } from 'vue'
import { ElMessage } from 'element-plus'
import { isTauriEnv } from '@/config/server'

const visible = ref(false)
let resolveFn: ((accepted: boolean) => void) | null = null

function open(): Promise<boolean> {
  return new Promise((resolve) => {
    resolveFn = resolve
    visible.value = true
  })
}

async function onAccept() {
  visible.value = false
  if (isTauriEnv()) {
    try {
      const { load } = await import('@tauri-apps/plugin-store')
      const store = await load('app-state.json', { autoSave: false })
      await store.set('riskAccepted', true)
      await store.save()
    } catch {
      // ignore store errors
    }
  }
  resolveFn?.(true)
  resolveFn = null
}

function onDecline() {
  visible.value = false
  ElMessage.warning('您需要同意风险声明才能使用本软件')
  resolveFn?.(false)
  resolveFn = null
  if (isTauriEnv()) {
    import('@tauri-apps/plugin-process').then(({ exit }) => exit(0))
  }
}

defineExpose({ open })
</script>

<style scoped lang="scss">
.risk-dialog {
  :deep(.el-dialog__body) {
    padding: 16px 20px;
  }
}

.risk-content {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.risk-alert {
  margin-bottom: 0;
}

.risk-text {
  font-size: var(--kk-font-size-base);
  line-height: 1.8;
  color: var(--el-text-color-primary);

  p {
    margin: 8px 0;
  }

  ol {
    padding-left: 20px;
    margin: 8px 0;

    li {
      margin: 4px 0;
    }
  }

  strong {
    color: var(--el-color-warning);
  }
}
</style>