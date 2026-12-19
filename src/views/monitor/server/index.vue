<template>
  <div class="server-page">
    <TitleArea title="服务器监控" subtitle="JVM 与主机运行指标：CPU、内存、磁盘与系统信息" />

    <div class="toolbar">
      <el-button :icon="Refresh" :loading="loading" @click="load">刷新</el-button>
    </div>

    <StateBlock v-if="loadError" type="error" :title="`服务器监控加载失败：${loadError}`">
      <el-button type="primary" @click="load">重试</el-button>
    </StateBlock>

    <template v-else>
    <el-row :gutter="16">
      <el-col :span="8">
        <el-card shadow="never" class="metric-card">
          <template #header><span>CPU</span></template>
          <div class="metric-body">
            <div class="big-pct">{{ cpu.systemCpuLoad }}<small>%</small></div>
            <el-progress type="dashboard" :percentage="toPct(cpu.systemCpuLoad)" :width="120" />
            <ul class="kv">
              <li><span>核心数</span><b>{{ cpu.cpuCount }}</b></li>
              <li><span>系统负载</span><b>{{ cpu.systemCpuLoad }}%</b></li>
              <li><span>进程负载</span><b>{{ cpu.processCpuLoad }}%</b></li>
              <li><span>空闲</span><b>{{ cpu.freeCpuLoad }}%</b></li>
              <li><span>OS</span><b>{{ cpu.osName }}</b></li>
            </ul>
          </div>
        </el-card>
      </el-col>

      <el-col :span="8">
        <el-card shadow="never" class="metric-card">
          <template #header><span>JVM 内存</span></template>
          <div class="metric-body">
            <div class="big-pct">{{ jvm.heapUsage }}<small>%</small></div>
            <el-progress type="dashboard" :percentage="toPct(jvm.heapUsage)" :width="120" :color="jvmColor" />
            <ul class="kv">
              <li><span>Java</span><b>{{ jvm.javaVersion }}</b></li>
              <li><span>虚拟机</span><b>{{ jvm.jvmName }}</b></li>
              <li><span>已用堆</span><b>{{ jvm.heapUsed }}</b></li>
              <li><span>最大堆</span><b>{{ jvm.heapMax }}</b></li>
              <li><span>运行时长</span><b>{{ jvm.jvmUptime }}</b></li>
            </ul>
          </div>
        </el-card>
      </el-col>

      <el-col :span="8">
        <el-card shadow="never" class="metric-card">
          <template #header><span>主机信息</span></template>
          <div class="metric-body">
            <ul class="kv wide">
              <li><span>主机名</span><b>{{ os.computerName }}</b></li>
              <li><span>IP 地址</span><b>{{ os.computerIp }}</b></li>
              <li><span>操作系统</span><b>{{ os.osName }}</b></li>
              <li><span>架构</span><b>{{ os.osArch }}</b></li>
              <li><span>版本</span><b>{{ os.osVersion }}</b></li>
              <li><span>处理器数</span><b>{{ os.availableProcessors }}</b></li>
            </ul>
          </div>
        </el-card>
      </el-col>
    </el-row>

    <el-card shadow="never" class="disk-card">
      <template #header><span>磁盘</span></template>
      <el-table :data="disks" stripe>
        <el-table-column prop="diskName" label="盘符" width="120" />
        <el-table-column prop="diskPath" label="文件系统" width="160" />
        <el-table-column prop="diskTotal" label="总大小" width="140" />
        <el-table-column prop="diskUsed" label="已用" width="140" />
        <el-table-column prop="diskFree" label="可用" width="140" />
        <el-table-column label="使用率" min-width="220">
          <template #default="{ row }">
            <el-progress :percentage="toPct(row.diskUsage)" :color="toPct(row.diskUsage) > 85 ? '#f56c6c' : '#67c23a'" />
          </template>
        </el-table-column>
      </el-table>
    </el-card>
    </template>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, onMounted } from 'vue'
import { Refresh } from '@element-plus/icons-vue'
import { getServerMonitor } from '@/api/modules/monitor'
import TitleArea from '@/components/business/TitleArea.vue'
import StateBlock from '@/components/common/StateBlock.vue'

defineOptions({ name: 'MonitorServer' })

const loading = ref(false)
const loadError = ref('')
const cpu = reactive<any>({})
const jvm = reactive<any>({})
const os = reactive<any>({})
const disks = ref<any[]>([])

function toPct(v: any) {
  const n = parseFloat(v)
  if (isNaN(n)) return 0
  return Math.min(100, Math.max(0, Number(n.toFixed(2))))
}
const jvmColor = '#409eff'

function errTextOf(e: unknown, fallback: string): string {
  if (e instanceof Error && e.message) return e.message
  const resp = (e as { response?: { data?: { msg?: string } } })?.response?.data
  if (resp?.msg) return resp.msg
  if (typeof e === 'string' && e) return e
  return fallback
}

async function load() {
  loading.value = true
  loadError.value = ''
  try {
    const res = await getServerMonitor()
    const data = (res as any)?.data?.data || {}
    Object.assign(cpu, data.cpu || {})
    Object.assign(jvm, data.jvm || {})
    Object.assign(os, data.os || {})
    disks.value = data.disk || []
  } catch (e) {
    loadError.value = errTextOf(e, '未知错误')
  } finally { loading.value = false }
}
onMounted(load)
</script>

<style scoped>
.server-page { padding: 20px; }
.toolbar { margin-bottom: 16px; }
.metric-card { margin-bottom: 16px; }
.metric-body { display: flex; flex-direction: column; align-items: center; gap: 10px; }
.big-pct { font-size: var(--kk-font-size-3xl); font-weight: 700; color: var(--el-color-primary); }
.big-pct small { font-size: var(--kk-font-size-base); }
.kv { list-style: none; padding: 0; margin: 4px 0 0; width: 100%; }
.kv li { display: flex; justify-content: space-between; padding: 4px 0; font-size: var(--kk-font-size-body); border-bottom: 1px dashed var(--el-border-color-lighter); }
.kv.wide li { font-size: var(--kk-font-size-base); }
.disk-card { margin-top: 4px; }
</style>
