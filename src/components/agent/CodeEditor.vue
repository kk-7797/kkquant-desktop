<script setup lang="ts">
import { ref, computed, watch } from 'vue'
import hljs from 'highlight.js'
import 'highlight.js/styles/atom-one-dark.css'

const props = defineProps<{ modelValue: string; language?: string }>()
const emit = defineEmits<{ (e: 'update:modelValue', v: string): void }>()

const code = ref(props.modelValue)
watch(
  () => props.modelValue,
  (v) => (code.value = v)
)
watch(code, (v) => emit('update:modelValue', v))

const gutterRef = ref<HTMLElement>()
const preRef = ref<HTMLElement>()

const lineCount = computed(() => code.value.split('\n').length)
const gutter = computed(() => Array.from({ length: lineCount.value }, (_, i) => i + 1))

const highlighted = computed(() => {
  const lang = props.language || 'javascript'
  const src = code.value || ''
  try {
    if (hljs.getLanguage(lang)) {
      return hljs.highlight(src, { language: lang }).value
    }
    return hljs.highlightAuto(src).value
  } catch {
    return src.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
  }
})

function syncScroll(e: Event) {
  const ta = e.target as HTMLTextAreaElement
  if (preRef.value) {
    preRef.value.scrollTop = ta.scrollTop
    preRef.value.scrollLeft = ta.scrollLeft
  }
  if (gutterRef.value) {
    gutterRef.value.style.transform = `translateY(${-ta.scrollTop}px)`
  }
}

function indent() {
  code.value += '    '
}
</script>

<template>
  <div class="editor">
    <div class="gutter">
      <div ref="gutterRef" class="gutter-inner">
        <div v-for="n in gutter" :key="n" class="ln">{{ n }}</div>
      </div>
    </div>
    <div class="code-wrap">
      <pre ref="preRef" class="highlight" aria-hidden="true"><code v-html="highlighted + '\n'" /></pre>
      <textarea
        v-model="code"
        class="code"
        spellcheck="false"
        @scroll="syncScroll"
        @keydown.tab.prevent="indent"
      />
    </div>
  </div>
</template>

<style scoped>
.editor {
  display: flex;
  height: 100%;
  background: var(--kk-bg-card);
  border: 1px solid var(--kk-border-card);
  border-radius: var(--kk-radius-md);
  overflow: hidden;
}
.gutter {
  padding: 10px 8px;
  text-align: right;
  color: var(--kk-text-muted);
  background: var(--kk-bg-activity);
  font-family: var(--kk-font-mono);
  font-size: var(--kk-font-size-sm);
  overflow: hidden;
}
.gutter-inner {
  will-change: transform;
}
.ln {
  line-height: 1.5;
}
.code-wrap {
  position: relative;
  flex: 1;
  overflow: hidden;
}
.highlight,
.code {
  position: absolute;
  inset: 0;
  margin: 0;
  padding: 10px;
  font-family: var(--kk-font-mono);
  font-size: var(--kk-font-size-sm);
  line-height: 1.5;
  white-space: pre;
  tab-size: 4;
  border: 0;
  overflow: auto;
  box-sizing: border-box;
}
.highlight {
  pointer-events: none;
  color: var(--kk-text-primary);
  z-index: 0;
}
.code {
  background: transparent;
  color: transparent;
  caret-color: var(--kk-text-primary);
  resize: none;
  outline: none;
  z-index: 1;
}
.code::selection {
  background: rgba(59, 130, 246, 0.3);
}
</style>
