<script setup lang="ts">
/**
 * 首启风险提示与免责声明（2026-11-17）
 *
 * 交互口径（产品要求原文的落地）：
 *  - 只在**第一次打开软件**出现：确认后写本机安全存储，之后启动不再出现；
 *  - 必须有"复制"这个动作，且把确认语**粘贴回来校验一致**，才允许点「同意并继续」——
 *    只给勾选框等于让用户闭眼点过；
 *  - 「不同意」不是把弹窗关掉继续用，而是退出应用：没有同意就不该进入功能。
 *
 * 为什么粘贴而不是自己输入：
 *  - 复制/粘贴是两极低成本的"我真的读到这句了"的证明，且不会因为输入法/标点差异
 *    把人卡住（校验前统一归一化）。
 */
import { computed, ref } from 'vue'
import { ElMessage } from 'element-plus'
import {
  DISCLAIMER_PARAGRAPHS,
  DISCLAIMER_PHRASE,
  DISCLAIMER_TITLE,
  acceptDisclaimer,
  pledgeMatches
} from '@/config/legal'
import { isTauri } from '@/composables/useTauri'

const emit = defineEmits<{ (e: 'accepted'): void }>()

const pasted = ref('')
const copied = ref(false)
const copyHint = ref('')

/** 与确认语一致才放行；空格/标点差异已被归一化吸收 */
const matched = computed(() => pledgeMatches(pasted.value))
const canAgree = computed(() => matched.value)

/**
 * 正文里的 `**加粗**` 转成 <strong>。
 * 先把整段做 HTML 转义，再只替换我们自己写入的星号标记，避免把原文里的 < > & 当成标签注入。
 */
function escapeHtml(text: string): string {
  return String(text)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
}

function renderParagraph(text: string): string {
  return escapeHtml(text).replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
}

async function copyPhrase() {
  const text = DISCLAIMER_PHRASE
  try {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(text)
    } else {
      throw new Error('no clipboard api')
    }
    copied.value = true
    copyHint.value = '已复制，粘贴到下方输入框即可'
  } catch {
    // 降级：选中一个临时 textarea 让用户自己按 Ctrl+C（WebView2 某些策略下禁 clipboard API）
    try {
      const ta = document.createElement('textarea')
      ta.value = text
      ta.style.position = 'fixed'
      ta.style.opacity = '0'
      document.body.appendChild(ta)
      ta.select()
      const ok = document.execCommand('copy')
      document.body.removeChild(ta)
      copied.value = true
      copyHint.value = ok ? '已复制，粘贴到下方输入框即可' : '请手动选中下面那句确认语，按 Ctrl+C 复制'
    } catch {
      copyHint.value = '请手动选中下面那句确认语，按 Ctrl+C 复制'
    }
  }
}

function agree() {
  if (!canAgree.value) {
    ElMessage.warning('请先复制确认语并粘贴到输入框，内容一致后才能继续')
    return
  }
  acceptDisclaimer(isTauri() ? 'desktop' : 'web-dev')
  emit('accepted')
}

async function disagree() {
  if (isTauri()) {
    try {
      const { getCurrentWindow } = await import('@tauri-apps/api/window')
      await getCurrentWindow().close()
      return
    } catch {
      /* 落到下面的兜底 */
    }
  }
  ElMessage.warning('未同意声明，无法使用本软件。关闭窗口即退出。')
  try {
    // 非 Tauri（开发/网页态）：直接关窗不可靠，回到一个空白页而不是留在弹窗后面
    window.close()
  } catch {
    /* ignore */
  }
}
</script>

<template>
  <div class="dg-mask" role="dialog" aria-modal="true" :aria-label="DISCLAIMER_TITLE">
    <div class="dg-panel">
      <header class="dg-head">
        <h1>{{ DISCLAIMER_TITLE }}</h1>
        <p class="dg-sub">首次使用需阅读并确认；确认后本机记住，不再重复提示。</p>
      </header>

      <section class="dg-body">
        <p
          v-for="(p, i) in DISCLAIMER_PARAGRAPHS"
          :key="i"
          class="dg-para"
          v-html="renderParagraph(p)"
        />
      </section>

      <section class="dg-confirm">
        <div class="dg-phrase-row">
          <code class="dg-phrase">{{ DISCLAIMER_PHRASE }}</code>
          <button class="dg-copy" type="button" data-testid="disclaimer-copy" @click="copyPhrase">
            {{ copied ? '再次复制' : '复制确认语' }}
          </button>
        </div>
        <p class="dg-copy-hint">{{ copyHint || '点右侧按钮复制这句确认语，再粘贴到下面输入框' }}</p>

        <textarea
          v-model="pasted"
          class="dg-input"
          data-testid="disclaimer-input"
          rows="3"
          placeholder="在此粘贴刚才复制的确认语（内容必须一致）"
        />

        <p class="dg-state" :class="matched ? 'ok' : 'bad'" data-testid="disclaimer-state">
          {{ matched ? '✓ 已核对一致，可以同意' : '尚未一致：请完整粘贴上面的确认语' }}
        </p>
      </section>

      <footer class="dg-foot">
        <button class="dg-btn ghost" type="button" @click="disagree">不同意，退出</button>
        <button
          class="dg-btn primary"
          type="button"
          data-testid="disclaimer-agree"
          :disabled="!canAgree"
          @click="agree"
        >
          同意并继续
        </button>
      </footer>
    </div>
  </div>
</template>

<style scoped>
.dg-mask {
  position: fixed;
  inset: 0;
  z-index: 3000;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 24px;
  background: var(--kk-a-ink3-920);
  backdrop-filter: blur(4px);
  /* fixed 层不受 #app 圆角裁剪，自己裁一次，避免四角是方角 */
  border-radius: var(--kk-radius-sm);
}
.dg-panel {
  width: min(760px, 100%);
  max-height: 88vh;
  display: flex;
  flex-direction: column;
  gap: 14px;
  padding: 24px 26px 18px;
  border-radius: var(--kk-radius-panel);
  background: var(--kk-bg-card);
  border: 1px solid var(--kk-border);
  color: var(--kk-text-primary);
  box-shadow: 0 18px 50px var(--kk-a-b-550);
}
.dg-head h1 {
  margin: 0;
  font-size: var(--kk-font-size-title);
  font-weight: 600;
}
.dg-sub {
  margin: 6px 0 0;
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-muted);
}
.dg-body {
  overflow: auto;
  padding: 14px 16px;
  border-radius: var(--kk-radius-card-sm);
  background: var(--kk-bg-content);
  border: 1px solid var(--kk-border);
  max-height: 42vh;
}
.dg-para {
  margin: 0 0 10px;
  font-size: var(--kk-font-size-body);
  line-height: 1.7;
  color: var(--kk-text-secondary);
}
.dg-para:last-child {
  margin-bottom: 0;
}
.dg-para strong {
  color: var(--kk-brand);
  font-weight: 600;
}
.dg-confirm {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.dg-phrase-row {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 10px 12px;
  border-radius: var(--kk-radius-sm);
  border: 1px dashed var(--kk-border-control);
  background: var(--kk-bg-card-hover);
}
.dg-phrase {
  flex: 1;
  min-width: 0;
  font-size: var(--kk-font-size-dense-md);
  line-height: 1.6;
  color: var(--kk-brand);
  white-space: normal;
  word-break: break-all;
}
.dg-copy {
  flex: 0 0 auto;
  padding: 5px 10px;
  border-radius: var(--kk-radius-control);
  border: 1px solid var(--kk-border-control);
  background: var(--kk-border);
  color: var(--kk-text-secondary);
  font-size: var(--kk-font-size-sm);
  cursor: pointer;
}
.dg-copy-hint {
  margin: 0;
  font-size: var(--kk-font-size-dense-sm);
  color: var(--kk-text-muted);
}
.dg-input {
  width: 100%;
  resize: none;
  padding: 9px 11px;
  border-radius: var(--kk-radius-sm);
  border: 1px solid var(--kk-border-control);
  background: var(--kk-bg-card-hover);
  color: var(--kk-text-primary);
  font-size: var(--kk-font-size-dense-md);
  line-height: 1.6;
  outline: none;
}
.dg-input:focus {
  border-color: var(--kk-bg-button-primary);
}
.dg-state {
  margin: 0;
  font-size: var(--kk-font-size-sm);
}
.dg-state.ok {
  color: var(--kk-color-success);
}
.dg-state.bad {
  color: var(--kk-text-muted);
}
.dg-foot {
  display: flex;
  justify-content: flex-end;
  gap: 10px;
  padding-top: 4px;
  border-top: 1px solid var(--kk-border);
}
.dg-btn {
  padding: 8px 16px;
  border-radius: var(--kk-radius-sm);
  font-size: var(--kk-font-size-body);
  cursor: pointer;
}
.dg-btn.ghost {
  background: transparent;
  border: 1px solid var(--kk-border-control);
  color: var(--kk-text-muted);
}
.dg-btn.primary {
  background: var(--kk-bg-button-primary);
  border: none;
  color: var(--kk-text-on-primary);
}
.dg-btn.primary[disabled] {
  opacity: 0.45;
  cursor: not-allowed;
}
</style>
