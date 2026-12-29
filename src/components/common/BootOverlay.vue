<template>
  <div class="boot-overlay" :class="{ 'is-failed': failed }">
    <div class="boot-aurora" />
    <div class="boot-card">
      <div class="boot-logo">
        <div class="boot-ring" />
        <div class="boot-logo-icon">
          <svg viewBox="0 0 32 32" width="46" height="46" fill="none" xmlns="http://www.w3.org/2000/svg">
            <path d="M6 13L8 3L14 10Z" fill="currentColor" />
            <path d="M26 13L24 3L18 10Z" fill="currentColor" />
            <ellipse cx="16" cy="19" rx="11" ry="9" fill="currentColor" />
            <ellipse cx="12" cy="17" rx="1.5" ry="2.2" fill="#1B1405" />
            <ellipse cx="20" cy="17" rx="1.5" ry="2.2" fill="#1B1405" />
            <path d="M16 20.5L14.5 22L17.5 22Z" fill="#1B1405" />
          </svg>
        </div>
      </div>

      <div class="boot-title">KKQuant</div>
      <div class="boot-subtitle">{{ subtitle }}</div>

      <div class="boot-progress">
        <div class="boot-progress-bar" />
      </div>

      <div class="boot-status">{{ status }}</div>
      <ul class="boot-steps">
        <li v-for="s in steps" :key="s.key" :class="['boot-step', `is-${s.state}`]">
          <span class="boot-step-dot" />
          <span class="boot-step-text">{{ s.label }}</span>
        </li>
      </ul>
      <div class="boot-meta">{{ elapsedText }} · {{ etaText }}</div>
    </div>
  </div>
</template>

<script setup lang="ts">
/**
 * 启动层：盖在主窗口最上层，环境没准备好之前既不给看半初始化的界面，也不接收点击。
 *
 * 为什么不用独立窗口：实测 Windows 上那个透明 splash 窗口的 WebView 一直画不出内容
 * （只透出一条原生菜单栏），用户完全看不到动画。做成主窗口内的全屏层，渲染路径和
 * 业务界面完全一致，一定画得出来。
 */
import { computed, onMounted, onUnmounted, ref } from 'vue'

const props = defineProps<{ status: string; failed: boolean }>()

const elapsed = ref(0)
let timer: ReturnType<typeof setInterval> | null = null

const elapsedText = computed(() => {
  if (elapsed.value < 60) return `已等待 ${elapsed.value} 秒`
  return `已等待 ${Math.floor(elapsed.value / 60)} 分 ${elapsed.value % 60} 秒`
})

const subtitle = computed(() => {
  if (props.failed) return '启动遇到问题，即将进入主界面'
  if (elapsed.value > 25) return '启动比平时慢，正在等待本机引擎响应'
  return '正在准备运行环境'
})

/**
 * 分阶段进度（P3）：之前只有一句「已等待 N 秒」，2 分半里用户不知道卡在哪一步。
 * 阶段由 Rust 侧 `boot:status` 文案驱动（见 runtime.rs 的 emit_boot 调用），
 * 这里只做关键词归类，不改协议。
 */
const STEPS = [
  { key: 'check', label: '检查运行环境' },
  { key: 'prepare', label: '准备 Python 与依赖' },
  { key: 'start', label: '启动本机引擎' },
  { key: 'ready', label: '进入主界面' },
]

const activeIndex = computed(() => {
  const s = props.status || ''
  if (props.failed) return STEPS.length - 1
  if (/已就绪|进入主界面|进入工作台/.test(s)) return 3
  if (/启动引擎|拉起引擎|等待引擎|启动本机量化引擎|正在启动/.test(s)) return 2
  if (/venv|依赖|Python|安装|运行环境/.test(s)) return 1
  return 0
})

const steps = computed(() =>
  STEPS.map((s, i) => ({
    ...s,
    state: i < activeIndex.value ? 'done' : i === activeIndex.value ? 'active' : 'todo',
  }))
)

/** 预估：首次装依赖 1–3 分钟；装完之后再启动通常 10–20 秒 */
const etaText = computed(() => {
  if (props.failed) return '即将进入界面，可在设置里一键修复运行环境'
  if (activeIndex.value >= 3) return '马上就好'
  if (elapsed.value > 60) return '比平时慢，仍在等引擎响应（首次装依赖会更久）'
  if (activeIndex.value === 2) return '通常 10–30 秒；首次可能要 1–3 分钟'
  return '首次启动约 1–3 分钟，之后通常 10–20 秒'
})

onMounted(() => {
  timer = setInterval(() => {
    elapsed.value += 1
  }, 1000)
})

onUnmounted(() => {
  if (timer) clearInterval(timer)
})
</script>

<style scoped lang="scss">
// 全屏层：z-index 高于业务界面与 Element Plus 浮层，拦截下层的所有鼠标事件
.boot-overlay {
  position: fixed;
  inset: 0;
  z-index: 9999;
  display: flex;
  align-items: center;
  justify-content: center;
  background: var(--kk-bg-content);
  /* 窗口是 transparent + CSS 圆角，fixed 层不受 body 的圆角约束，这里自己裁一次 */
  border-radius: var(--kk-radius-sm);
  overflow: hidden;
  user-select: none;
  cursor: default;
  -webkit-app-region: drag;
}

// 极光氛围：和主界面的黑金口径保持一致，避免启动层与主界面切换时色差突兀
.boot-aurora {  position: absolute;
  inset: 0;
  background-image:
    radial-gradient(720px 520px at 12% -10%, var(--kk-a-brand-160), transparent 62%),
    radial-gradient(640px 460px at 96% 108%, var(--kk-a-brand-070), transparent 60%),
    linear-gradient(var(--kk-a-w-014) 1px, transparent 1px),
    linear-gradient(90deg, var(--kk-a-w-014) 1px, transparent 1px);
  background-size: auto, auto, 48px 48px, 48px 48px;
  pointer-events: none;
}

.boot-card {
  position: relative;
  width: 360px;
  padding: 30px 30px 22px;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 13px;
  border-radius: var(--kk-radius-xl);
  background: var(--kk-a-ink2-860);
  border: 1px solid var(--kk-a-brand-140);
  box-shadow: 0 24px 60px var(--kk-a-b-550), inset 0 1px 0 var(--kk-a-w-040);
  color: var(--kk-text-primary);
}

.boot-logo {
  position: relative;
  display: flex;
  align-items: center;
  justify-content: center;
  width: 84px;
  height: 84px;
}

.boot-ring {
  position: absolute;
  inset: 0;
  border-radius: 50%;
  border: 1px solid var(--kk-a-brand-380);
  animation: boot-ring 2.4s ease-in-out infinite;
}

.boot-logo-icon {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 64px;
  height: 64px;
  border-radius: var(--kk-radius-lg);
  background: linear-gradient(135deg, var(--kk-brand-light) 0%, var(--kk-brand) 55%, var(--kk-brand-deep) 100%);
  color: var(--kk-text-primary);
  box-shadow: 0 10px 30px var(--kk-a-brand-320);
  animation: boot-pulse 2s ease-in-out infinite;
}

.boot-title {
  font-size: var(--kk-font-size-title);
  font-weight: 700;
  letter-spacing: 3px;
  color: var(--kk-text-primary);
}

.boot-subtitle {
  font-size: var(--kk-font-size-sm);
  letter-spacing: 0.5px;
  color: var(--kk-text-tertiary);
}

.boot-progress {
  width: 220px;
  height: 3px;
  border-radius: var(--kk-radius-pill);
  background: var(--kk-a-w-060);
  overflow: hidden;
}

.boot-progress-bar {
  width: 38%;
  height: 100%;
  border-radius: var(--kk-radius-pill);
  background: linear-gradient(90deg, transparent, var(--kk-brand), transparent);
  animation: boot-slide 1.6s ease-in-out infinite;
}

.boot-status {
  font-size: var(--kk-font-size-dense-md);
  line-height: 1.6;
  text-align: center;
  color: var(--kk-text-secondary);
  min-height: 20px;
}

.boot-meta {
  font-size: var(--kk-font-size-xs);
  color: var(--kk-text-tertiary);
  font-variant-numeric: tabular-nums;
}

.boot-steps {
  width: 100%;
  margin: 2px 0 0;
  padding: 0;
  list-style: none;
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.boot-step {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: var(--kk-font-size-dense-sm);
  color: var(--kk-text-tertiary);
  transition: color 0.2s ease;
}

.boot-step-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--kk-a-w-140);
  flex: 0 0 auto;
}

.is-done {
  color: var(--kk-text-tertiary);
}

.is-done .boot-step-dot {
  background: var(--kk-a-brand-550);
}

.is-active {
  color: var(--kk-brand-light);
}

.is-active .boot-step-dot {
  background: var(--kk-brand);
  box-shadow: 0 0 0 3px var(--kk-a-brand-160);
}

.is-failed .boot-status {
  color: var(--kk-brand);
}

/* 最大化时窗口铺满工作区，圆角归零，否则四角会漏出桌面。
   :global(...) 要包住整条选择器，否则 scoped CSS 会把选择器编译成 html.is-maximized 本身。 */
:global(html.is-maximized .boot-overlay) {
  border-radius: 0;
}

@keyframes boot-pulse {
  0%,
  100% {
    transform: scale(1);
    box-shadow: 0 10px 30px var(--kk-a-brand-280);
  }
  50% {
    transform: scale(1.04);
    box-shadow: 0 14px 40px var(--kk-a-brand-500);
  }
}

@keyframes boot-ring {
  0%,
  100% {
    transform: scale(1);
    opacity: 0.5;
  }
  50% {
    transform: scale(1.12);
    opacity: 0.16;
  }
}

@keyframes boot-slide {
  0% {
    transform: translateX(-110%);
  }
  100% {
    transform: translateX(320%);
  }
}
</style>
