<script setup lang="ts">
/**
 * 本机运行环境引导设置（Part B + Part C）
 *
 * 三步向导：① 检测现状 → ② 二选一（一键安装 bundled / 选择已有 Python custom）→ ③ 执行 + 依赖管理。
 *
 * 关键口径：
 *  - custom 只是"借用户的 Python 建隔离 venv"，不直接用它、不动系统环境；
 *  - 依赖安装只收包名 + source，绝不收命令行；在线镜像由 Rust 侧环境变量决定，前端不可注入 URL；
 *  - 装包前 Rust 会停引擎、装完重启，UI 这里的进度来自 runtime:setup-progress 事件。
 */
import { ref, computed, onMounted, onUnmounted } from 'vue'
import { ElMessage } from 'element-plus'
import { invoke, listen, isTauri, type UnlistenFn } from '@/composables/useTauri'
import {
  getPythonChoice,
  probePythonInterpreter,
  setPythonChoice,
  installLocalRuntime,
  listInstalledPackages,
  listBundledWheels,
  pipInstallPackages,
  pipUninstallPackage,
  diagnoseLocalRuntime,
  type PythonChoiceInfo,
  type PythonProbeResult,
  type PipPackageInfo,
  type PythonEnvMode
} from '@/api/modules/local'

const props = defineProps<{ open: boolean }>()
const emit = defineEmits<{
  (e: 'update:open', value: boolean): void
  (e: 'installed'): void
}>()

/**
 * 浏览器预览（非桌面端）读不到本机 Python / venv / 随包依赖，也装不了。
 * 这种环境下不能发起任何 invoke：invoke 不回也不拒时，界面会永远停在
 * 「正在检测…」，同时又并列一条"请确认桌面运行时已就绪"的红色错误，看起来像卡死。
 */
const preview = !isTauri()
/** 桌面端检测也可能因 Rust 侧未就绪而不返回：超过这个时间就当失败，给「重新检测」而不是一直转圈 */
const DETECT_TIMEOUT_MS = 12000

const step = ref(1)
const loading = ref(false)
const error = ref('')
const progress = ref('')
const info = ref<PythonChoiceInfo | null>(null)
const diagText = ref('')
const diagLoading = ref(false)

const mode = ref<PythonEnvMode>('bundled')
const customPath = ref('')
const probe = ref<PythonProbeResult | null>(null)
/** probe 结果对应的路径；与当前输入不一致时结果作废，避免切换路径后旧结果覆盖新结果 */
const probedPath = ref('')
const probing = ref(false)
let probeSeq = 0

const packages = ref<PipPackageInfo[]>([])
const bundledWheels = ref<Set<string>>(new Set())
const pkgNames = ref('')
const pkgSource = ref<'bundled' | 'online'>('bundled')
const PRESET_PACKAGES = ['akshare', 'backtrader', 'ta-lib', 'numpy', 'pandas']

/** 预设是否随包可离线装；以 Rust 扫描的真实 whl 为准，不在前端硬编码 */
function presetOffline(name: string): boolean {
  return bundledWheels.value.has(name.toLowerCase().replace('_', '-'))
}

const engineHealthy = computed(() => info.value?.runtime_status?.includes('健康') ?? false)
const canProceed = computed(() => {
  if (loading.value || probing.value) return false
  if (mode.value === 'bundled') return true
  const path = customPath.value.trim()
  return Boolean(path) && probe.value?.ok === true && probedPath.value === path
})

let unlisten: UnlistenFn | null = null
let disposed = false

onMounted(async () => {
  if (!isTauri()) return
  const fn = await listen<string>('runtime:setup-progress', (payload) => {
    if (disposed) return
    progress.value = typeof payload === 'string' ? payload : JSON.stringify(payload)
  })
  // await 期间组件可能已卸载：立刻释放监听器，避免残留订阅
  if (disposed) { fn(); return }
  unlisten = fn
})

onUnmounted(() => {
  disposed = true
  unlisten?.()
  unlisten = null
})

/** 统一可见性入口：安装/检测进行中禁止任何途径关闭（X / ESC / 父级改 open），避免任务与销毁竞态 */
function onVisibleChange(next: boolean) {
  if (!next && loading.value) return
  emit('update:open', next)
}

function close() {
  onVisibleChange(false)
}

async function detect() {
  if (preview) return
  loading.value = true
  error.value = ''
  let timer: ReturnType<typeof setTimeout> | undefined
  try {
    const timeout = new Promise<never>((_, reject) => {
      timer = setTimeout(
        () => reject(new Error(`检测超时（${DETECT_TIMEOUT_MS / 1000} 秒没有响应），请确认桌面运行时已就绪后点「重新检测」`)),
        DETECT_TIMEOUT_MS
      )
    })
    const [choice, wheels] = (await Promise.race([
      Promise.all([getPythonChoice(), listBundledWheels()]),
      timeout
    ])) as [PythonChoiceInfo | null, string[]]
    if (!choice) {
      // 检测失败不再静默进第 2 步（否则 bundled 模式可无条件放行安装）
      error.value = '无法读取本机运行环境状态，请确认桌面运行时已就绪后重试。'
      return
    }
    info.value = choice
    bundledWheels.value = new Set(wheels.map((w) => w.toLowerCase().replace('_', '-')))
    mode.value = (choice.mode === 'custom' ? 'custom' : 'bundled') as PythonEnvMode
    customPath.value = choice.custom_path || ''
    if (customPath.value) await doProbe()
    step.value = 2
  } catch (e) {
    error.value = (e as Error)?.message || String(e)
  } finally {
    if (timer) clearTimeout(timer)
    loading.value = false
  }
}

async function doProbe() {
  const seq = ++probeSeq
  const path = customPath.value.trim()
  probe.value = null
  probedPath.value = ''
  if (!path) return
  probing.value = true
  try {
    const result = await probePythonInterpreter(path)
    // 期间用户改了路径或重新探测：丢弃过期结果，不用它放行下一步
    if (seq !== probeSeq) return
    probe.value = result
    probedPath.value = path
  } finally {
    if (seq === probeSeq) probing.value = false
  }
}

async function pickPythonFile() {
  if (!isTauri()) {
    ElMessage.warning('仅桌面端支持选择本机文件')
    return
  }
  try {
    const path = await invoke<string | null>('open_dialog', {
      mode: 'open',
      filters: [['Python 解释器', 'exe'], ['所有文件', '*']]
    })
    if (path) {
      customPath.value = path
      await doProbe()
    }
  } catch (e) {
    error.value = (e as Error)?.message || String(e)
  }
}

async function applyMode() {
  if (!canProceed.value) return
  loading.value = true
  error.value = ''
  try {
    const msg = await setPythonChoice(mode.value, mode.value === 'custom' ? customPath.value : undefined)
    ElMessage.success(msg)
    step.value = 3
  } catch (e) {
    error.value = (e as Error)?.message || String(e)
  } finally {
    loading.value = false
  }
}

async function doInstall() {
  loading.value = true
  error.value = ''
  progress.value = ''
  try {
    const msg = await installLocalRuntime()
    ElMessage.success(msg)
    info.value = (await getPythonChoice()) ?? info.value
    await loadPackages()
    emit('installed')
  } catch (e) {
    error.value = (e as Error)?.message || String(e)
  } finally {
    loading.value = false
  }
}

async function loadPackages() {
  packages.value = await listInstalledPackages()
}

function applyPreset(p: string) {
  pkgNames.value = pkgNames.value ? `${pkgNames.value} ${p}` : p
  // 只要批次里含非随包依赖，就自动切到在线镜像，避免 bundled 下 --no-index 必然失败
  const names = pkgNames.value.split(/[\s,，]+/).filter(Boolean)
  if (names.some((n) => !presetOffline(n))) {
    pkgSource.value = 'online'
  }
}

async function doInstallPkgs() {
  const names = pkgNames.value.split(/[\s,，]+/).map((s) => s.trim()).filter(Boolean)
  if (!names.length) {
    ElMessage.warning('请填写要安装的包名')
    return
  }
  loading.value = true
  error.value = ''
  progress.value = ''
  try {
    const msg = await pipInstallPackages(names, pkgSource.value)
    ElMessage.success(msg)
    pkgNames.value = ''
    await loadPackages()
    emit('installed')
  } catch (e) {
    error.value = (e as Error)?.message || String(e)
  } finally {
    loading.value = false
  }
}

async function doUninstallPkg(name: string) {
  loading.value = true
  error.value = ''
  try {
    const msg = await pipUninstallPackage(name)
    ElMessage.success(msg)
    await loadPackages()
    emit('installed')
  } catch (e) {
    error.value = (e as Error)?.message || String(e)
  } finally {
    loading.value = false
  }
}

async function runDiag() {
  if (diagLoading.value) return
  diagLoading.value = true
  try {
    diagText.value = await diagnoseLocalRuntime()
  } catch (e) {
    diagText.value = `环境自检失败：${(e as Error)?.message || String(e) || '请求异常'}`
  } finally {
    diagLoading.value = false
  }
}

function onOpen() {
  if (!props.open || loading.value) return
  probeSeq += 1
  step.value = 1
  error.value = ''
  progress.value = ''
  diagText.value = ''
  probe.value = null
  probedPath.value = ''
  // 浏览器预览：一步 invoke 都不发，直接渲染说明块（否则会卡在「正在检测…」）
  if (preview) return
  void detect()
}
</script>

<template>
  <el-dialog
    :model-value="props.open"
    title="本机运行环境设置"
    width="640px"
    append-to-body
    destroy-on-close
    :show-close="!loading"
    :close-on-click-modal="false"
    :close-on-press-escape="!loading"
    @update:model-value="onVisibleChange"
    @open="onOpen"
  >
    <el-alert
      v-if="preview"
      type="warning"
      :closable="false"
      show-icon
      title="当前是浏览器预览环境：本机运行环境的检测与安装只在桌面端可用"
    />

    <el-steps v-if="!preview" :active="step - 1" align-center class="env-steps">
      <el-step title="检测现状" />
      <el-step title="选择方式" />
      <el-step title="安装与依赖" />
    </el-steps>

    <p v-if="error && !preview && step > 1" class="env-error">{{ error }}</p>

    <!-- 浏览器预览：只放说明，不摆一个永远转不完的「正在检测…」 -->
    <div v-if="preview" class="env-block">
      <p class="env-preview-title">这里读不到本机的 Python / venv / 随包依赖，也无法安装</p>
      <p class="env-hint">
        要检测或修复运行环境，请在桌面客户端（安装版，或 <code>pnpm tauri dev</code>）里打开同一处设置。
        浏览器里这段只是只读说明，不是故障。
      </p>
    </div>

    <!-- ① 检测（自动完成，展示结果） -->
    <div v-else-if="step === 1" class="env-block">
      <p v-if="loading">正在检测本机 Python 与运行环境…</p>
      <div v-else class="env-failed">
        <p class="env-error">{{ error || '没有拿到本机运行环境状态。' }}</p>
        <el-button size="small" @click="detect">重新检测</el-button>
      </div>
    </div>

    <!-- ② 二选一 -->
    <div v-else-if="step === 2" class="env-block">
      <div class="env-status">
        <span class="env-chip" :class="engineHealthy ? 'ok' : 'warn'">
          {{ info?.runtime_status || '未获取状态' }}
        </span>
        <span class="env-chip">{{ info?.current_version || '版本未知' }}</span>
      </div>

      <el-radio-group v-model="mode" class="env-modes" :disabled="loading">
        <el-radio value="bundled" class="env-radio">
          <div class="env-mode-title">一键安装（推荐）· 随包 Python</div>
          <div class="env-mode-desc">
            用安装包自带的 Python 3.11.9 创建隔离环境，离线安装全部依赖，全程不联网。
            <span v-if="info && !info.bundled_exists" class="env-warn">当前随包 Python 缺失。</span>
          </div>
        </el-radio>
        <el-radio value="custom" class="env-radio">
          <div class="env-mode-title">选择已有 Python</div>
          <div class="env-mode-desc">
            指定本机已有的 Python（3.10–3.12）。只借它创建隔离 venv，不改动你的系统环境。
          </div>
          <div v-if="mode === 'custom'" class="env-custom">
            <el-input
              v-model="customPath"
              placeholder="选择或粘贴 python.exe 路径"
              clearable
              @blur="doProbe"
            />
            <el-button :disabled="loading" @click="pickPythonFile">浏览…</el-button>
            <div v-if="probing" class="env-probe">探测中…</div>
            <div v-else-if="probe && probedPath === customPath.trim()" class="env-probe" :class="probe.ok ? 'ok' : 'bad'">
              {{ probe.ok ? '✓' : '✗' }} {{ probe.reason || probe.version }}
              <span v-if="probe.ready"> · 依赖已齐</span>
            </div>
          </div>
        </el-radio>
      </el-radio-group>
    </div>

    <!-- ③ 安装 + 依赖管理 -->
    <div v-else class="env-block">
      <div class="env-install">
        <el-button type="primary" :loading="loading" @click="doInstall">
          {{ info?.venv_ready ? '重新安装运行环境' : '一键安装运行环境' }}
        </el-button>
        <span class="env-hint">重建会删除旧 venv 并按当前选择重新安装，不影响你的策略与数据。</span>
      </div>

      <el-divider content-position="left">额外依赖（受控 pip）</el-divider>
      <p class="env-hint">
        只接受包名（可带版本，如 <code>ta-lib==0.4.0</code>），不执行任意命令；在线镜像由系统配置决定，前端无法注入地址。
      </p>
      <div class="env-pkg-input">
        <el-input
          v-model="pkgNames"
          placeholder="包名，空格或逗号分隔，如 akshare backtrader"
          clearable
        />
        <el-select v-model="pkgSource" class="env-pkg-source">
          <el-option label="随包离线" value="bundled" />
          <el-option label="在线镜像" value="online" />
        </el-select>
        <el-button type="primary" :loading="loading" @click="doInstallPkgs">安装</el-button>
      </div>
      <div class="env-presets">
        <span class="env-hint">常用（✓=随包离线可装）：</span>
        <el-tag
          v-for="p in PRESET_PACKAGES"
          :key="p"
          size="small"
          class="env-preset"
          :type="presetOffline(p) ? 'success' : 'info'"
          :title="presetOffline(p) ? '随包已含，可离线安装' : '随包未含，需选在线镜像'"
          @click="applyPreset(p)"
        >{{ presetOffline(p) ? '✓ ' : '' }}{{ p }}</el-tag>
      </div>

      <div class="env-pkg-list">
        <div class="env-pkg-row" v-for="pkg in packages" :key="pkg.name">
          <span class="env-pkg-name">{{ pkg.name }}</span>
          <span class="env-pkg-ver">{{ pkg.version }}</span>
          <el-button size="small" type="danger" plain :disabled="loading" @click="doUninstallPkg(pkg.name)">卸载</el-button>
        </div>
        <p v-if="!packages.length" class="env-hint">还没有读取到已安装的包，点「一键安装运行环境」后会加载。</p>
      </div>

      <div class="env-diag">
        <el-button size="small" plain :loading="diagLoading" @click="runDiag">运行环境自检</el-button>
        <pre v-if="diagText" class="env-diag-text">{{ diagText }}</pre>
      </div>
    </div>

    <div v-if="progress && loading" class="env-progress">{{ progress }}</div>

    <template #footer>
      <el-button :disabled="loading" @click="close">关闭</el-button>
      <el-button v-if="step === 2" type="primary" :disabled="!canProceed" :loading="loading" @click="applyMode">
        下一步
      </el-button>
    </template>
  </el-dialog>
</template>

<style scoped>
.env-steps { margin-bottom: 20px; }
.env-block { min-height: 160px; }
.env-preview-title { font-size: var(--kk-font-size-base); font-weight: 600; color: var(--kk-text-primary); margin: 0 0 8px; }
.env-failed { display: flex; flex-direction: column; align-items: flex-start; gap: 12px; }
.env-error { color: var(--kk-danger); font-size: var(--kk-font-size-body); margin: 0 0 12px; }
.env-status { display: flex; gap: 8px; margin-bottom: 14px; flex-wrap: wrap; }
.env-chip { font-size: var(--kk-font-size-sm); padding: 2px 10px; border-radius: var(--kk-radius-card-sm); border: 1px solid var(--kk-border); color: var(--kk-text-tertiary); }
.env-chip.ok { border-color: var(--kk-success); color: var(--kk-success); }
.env-chip.warn { border-color: var(--kk-warn); color: var(--kk-warn); }
.env-modes { display: flex; flex-direction: column; gap: 12px; width: 100%; }
.env-radio { height: auto; margin: 0; padding: 12px 14px; border: 1px solid var(--kk-border); border-radius: var(--kk-radius-sm); }
.env-mode-title { font-weight: 600; color: var(--kk-text-primary); }
.env-mode-desc { font-size: var(--kk-font-size-sm); color: var(--kk-text-secondary); margin-top: 4px; white-space: normal; line-height: 1.5; }
.env-warn { color: var(--kk-danger); }
.env-custom { display: flex; gap: 8px; align-items: center; margin-top: 10px; flex-wrap: wrap; }
.env-custom .el-input { flex: 1; min-width: 240px; }
.env-probe { width: 100%; font-size: var(--kk-font-size-sm); color: var(--kk-text-tertiary); }
.env-probe.ok { color: var(--kk-success); }
.env-probe.bad { color: var(--kk-danger); }
.env-install { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }
.env-hint { font-size: var(--kk-font-size-sm); color: var(--kk-text-secondary); line-height: 1.6; }
.env-pkg-input { display: flex; gap: 8px; align-items: center; }
.env-pkg-input .el-input { flex: 1; }
.env-pkg-source { width: 130px; }
.env-presets { display: flex; gap: 6px; align-items: center; margin-top: 8px; flex-wrap: wrap; }
.env-preset { cursor: pointer; }
.env-pkg-list { margin-top: 14px; max-height: 180px; overflow-y: auto; border: 1px solid var(--kk-border); border-radius: var(--kk-radius-sm); padding: 6px 10px; }
.env-pkg-row { display: flex; align-items: center; gap: 10px; padding: 4px 0; font-size: var(--kk-font-size-body); }
.env-pkg-name { color: var(--kk-text-primary); flex: 1; }
.env-pkg-ver { color: var(--kk-text-secondary); font-size: var(--kk-font-size-sm); }
.env-diag { margin-top: 10px; }
.env-diag-text { margin-top: 8px; padding: 10px; background: var(--kk-text-primary); border: 1px solid var(--kk-border); border-radius: var(--kk-radius-sm); font-size: var(--kk-font-size-xs); line-height: 1.6; color: var(--kk-text-tertiary); white-space: pre-wrap; max-height: 200px; overflow: auto; }
.env-progress { margin-top: 12px; padding: 8px 12px; background: var(--kk-success-bg); border: 1px solid var(--kk-success); border-radius: var(--kk-radius-control); font-size: var(--kk-font-size-sm); color: var(--kk-success); }
code { background: var(--kk-bg-card); padding: 1px 5px; border-radius: var(--kk-radius-xs); }
</style>
