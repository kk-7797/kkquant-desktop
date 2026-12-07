<template>
  <div class="page-container">
    <TitleArea title="异常中心" description="AI 日志诊断与一键修复（依赖 kk-ai 诊断服务）" />

    <el-row :gutter="16">
      <el-col :span="14">
        <el-card shadow="never" class="section-card">
          <template #header>异常日志输入</template>
          <el-input
            v-model="logText"
            type="textarea"
            :rows="12"
            placeholder="粘贴异常日志 / 堆栈 / 报错信息，发起 AI 诊断或一键修复"
          />
          <div class="actions">
            <el-button type="primary" :loading="diagnosing" @click="diagnose">AI 诊断</el-button>
            <el-button type="warning" :loading="fixing" @click="fix">一键修复</el-button>
            <el-button @click="logText = ''">清空</el-button>
          </div>
        </el-card>
      </el-col>
      <el-col :span="10">
        <el-card shadow="never" class="section-card">
          <template #header>
            <div class="card-head">
              <span>诊断结果</span>
              <el-tag v-if="diagStatus" size="small" :type="diagStatus === 'error' ? 'danger' : 'success'">{{ diagStatus }}</el-tag>
            </div>
          </template>
          <pre class="result" v-if="diagResult">{{ pretty(diagResult) }}</pre>
          <el-empty v-else description="暂无诊断结果" />
        </el-card>

        <el-card shadow="never" class="section-card fix-card">
          <template #header>
            <div class="card-head">
              <span>一键修复进度</span>
              <el-tag v-if="fixStatus" size="small" :type="fixTagType">{{ fixStatus }}</el-tag>
            </div>
          </template>
          <pre class="result" v-if="fixResult">{{ pretty(fixResult) }}</pre>
          <el-empty v-else description="尚未发起修复" />
        </el-card>
      </el-col>
    </el-row>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onUnmounted } from 'vue'
import { ElMessage } from 'element-plus'
import TitleArea from '@/components/business/TitleArea.vue'
import { logDiagnose, oneClickFixRun, getFixProgress } from '@/api/modules/ai-diagnose'

const logText = ref('')
const diagnosing = ref(false)
const fixing = ref(false)
const diagStatus = ref('')
const diagResult = ref<any>(null)
const fixStatus = ref('')
const fixResult = ref<any>(null)
let fixTimer: number | undefined

const fixTagType = computed(() => {
  if (fixStatus.value === 'SUCCESS' || fixStatus.value === '成功') return 'success'
  if (fixStatus.value === 'FAIL' || fixStatus.value === '失败' || fixStatus.value === 'TIMEOUT') return 'danger'
  return 'warning'
})

function pretty(v: any) {
  try {
    return typeof v === 'string' ? v : JSON.stringify(v, null, 2)
  } catch {
    return String(v)
  }
}

async function diagnose() {
  if (!logText.value.trim()) {
    ElMessage.warning('请先输入异常日志')
    return
  }
  diagnosing.value = true
  diagStatus.value = ''
  diagResult.value = null
  try {
    const res: any = await logDiagnose({ log: logText.value })
    diagResult.value = res?.data?.data ?? res?.data ?? res
    diagStatus.value = 'ok'
  } catch (e: any) {
    diagStatus.value = 'error'
    diagResult.value = { error: e?.response?.data?.msg || e?.message || '诊断失败' }
    ElMessage.error(e?.response?.data?.msg || e?.message || '诊断失败')
  } finally {
    diagnosing.value = false
  }
}

async function fix() {
  if (!logText.value.trim()) {
    ElMessage.warning('请先输入异常日志')
    return
  }
  fixing.value = true
  fixStatus.value = 'RUNNING'
  fixResult.value = null
  try {
    const res: any = await oneClickFixRun({ log: logText.value })
    const body = res?.data?.data ?? res?.data ?? {}
    const fixId = body?.fixId ?? body?.id
    if (!fixId) {
      fixStatus.value = 'SUCCESS'
      fixResult.value = body
      fixing.value = false
      return
    }
    fixTimer = window.setInterval(() => pollFix(fixId), 2000)
  } catch (e: any) {
    fixStatus.value = 'FAIL'
    fixResult.value = { error: e?.response?.data?.msg || e?.message || '修复失败（该接口通常需要网关内部密钥）' }
    ElMessage.error(e?.response?.data?.msg || e?.message || '修复失败')
    fixing.value = false
  }
}

async function pollFix(fixId: string) {
  try {
    const res: any = await getFixProgress(fixId)
    const body = res?.data?.data ?? res?.data ?? {}
    const st = body?.status ?? body?.state
    fixResult.value = body
    if (st === 'SUCCESS' || st === '成功' || st === 'DONE' || st === '完成') {
      fixStatus.value = 'SUCCESS'
      stopTimer()
    } else if (st === 'FAIL' || st === '失败' || st === 'TIMEOUT') {
      fixStatus.value = 'FAIL'
      stopTimer()
    } else {
      fixStatus.value = 'RUNNING'
    }
  } catch (e: any) {
    fixStatus.value = 'FAIL'
    fixResult.value = { error: e?.response?.data?.msg || e?.message }
    stopTimer()
  }
}

function stopTimer() {
  fixing.value = false
  if (fixTimer) {
    clearInterval(fixTimer)
    fixTimer = undefined
  }
}

onUnmounted(stopTimer)
</script>

<style scoped lang="scss">
.section-card {
  border-radius: var(--kk-radius-sm);
}
.fix-card {
  margin-top: 16px;
}
.actions {
  margin-top: 12px;
  display: flex;
  gap: 12px;
}
.card-head {
  display: flex;
  justify-content: space-between;
  align-items: center;
}
.result {
  margin: 0;
  max-height: 320px;
  overflow: auto;
  font-size: var(--kk-font-size-sm);
  line-height: 1.5;
  white-space: pre-wrap;
  word-break: break-all;
}
</style>
