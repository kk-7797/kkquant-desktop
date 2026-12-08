<!--
  向导式首屏（docs/demo/新手友好重构/01-向导式首屏.html 落地）
  三步走完再进工作台：选练手方式 → 数据存哪里 → 准备就绪。
  设计意图（demo 00）：一次只讲一件事；术语先翻译成人话；高级选项折叠到 <details> 里，
  新手默认看不见"单机/在线"这种并行概念。
-->
<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'

const router = useRouter()

const ONBOARDING_KEY = 'kk-onboarding-done'
const step = ref(1)
const account = ref<'paper' | 'browse'>('paper')
const storage = ref<'local' | 'cloud'>('local')

const steps = ['选练手方式', '数据存哪里', '准备就绪'] as const

const doneText = computed(() =>
  account.value === 'paper'
    ? '已为你打开模拟盘，初始虚拟资金 100,000.00 元'
    : '已为你打开行情浏览模式'
)
const storageText = computed(() =>
  storage.value === 'local' ? '数据保存在本机' : '登录后可同步到云端'
)

function finish() {
  try {
    localStorage.setItem(
      ONBOARDING_KEY,
      JSON.stringify({
        account: account.value,
        storage: storage.value,
        at: new Date().toISOString()
      })
    )
  } catch {
    /* 隐私模式写不进去也不阻断：下次进来再走一遍向导 */
  }
  router.push('/standalone')
}

function skip() {
  try {
    localStorage.setItem(ONBOARDING_KEY, JSON.stringify({ skipped: true, at: new Date().toISOString() }))
  } catch {
    /* ignore */
  }
  router.push('/standalone')
}
</script>

<template>
  <div class="bk-scope wizard-page">
    <div class="wizard-frame">
      <div class="titlebar">
        <span class="dot" /><span class="dot" /><span class="dot" />
        <div class="brand"><span class="brand-mark">KK</span><b>Quant</b></div>
        <div class="spacer" />
        <span class="mode-pill">新手指引中</span>
        <button class="bk-btn ghost sm skip" @click="skip">跳过引导</button>
      </div>

      <div class="wizard-body">
        <div class="steps">
          <template v-for="(s, i) in steps" :key="s">
            <div class="step" :class="{ on: step === i + 1, done: step > i + 1 }">
              <span class="n">{{ step > i + 1 ? '✓' : i + 1 }}</span>
              <span>{{ s }}</span>
            </div>
            <div v-if="i < steps.length - 1" class="step-line" />
          </template>
        </div>

        <!-- 步骤 1：练手方式 -->
        <template v-if="step === 1">
          <div class="wizard-head">
            <h2>你想先用什么方式开始？</h2>
            <p>第一次使用建议先从模拟盘开始：用虚拟资金走一遍完整流程，熟悉之后再考虑真实资金。</p>
          </div>

          <div class="option-grid">
            <button class="option" :class="{ sel: account === 'paper' }" @click="account = 'paper'">
              <div class="opt-top">
                <span class="opt-icon">
                  <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="3" y="6" width="18" height="13" rx="2" /><path d="M3 10h18" /></svg>
                </span>
                <h3>模拟盘练手</h3>
                <span class="rec">推荐</span>
              </div>
              <p>使用虚拟资金买卖，盈亏不涉及真钱；先熟悉信号、确认和持仓这些流程。</p>
              <div class="opt-cta">用模拟盘开始 →</div>
            </button>

            <button class="option" :class="{ sel: account === 'browse' }" @click="account = 'browse'">
              <div class="opt-top">
                <span class="opt-icon">
                  <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="11" cy="11" r="7" /><path d="m20 20-3.5-3.5" /></svg>
                </span>
                <h3>先只看行情</h3>
              </div>
              <p>暂不做交易，先浏览行情、策略讲解和历史回测结果，看懂了再动手。</p>
              <div class="opt-cta">先看看行情 →</div>
            </button>
          </div>

          <details class="advanced">
            <summary>我已了解，选择单机 / 在线模式（高级）</summary>
            <div class="adv-body">
              <div class="adv-row"><b>单机模式</b><span>不需要登录，断网可用；策略、回测、模拟盘都在本机完成，数据只存在这台电脑。</span></div>
              <div class="adv-row"><b>在线模式</b><span>登录账号后，策略可存云端，云端运行、云端回测、手机远程查看等能力都开放（客户端不收费）。</span></div>
            </div>
          </details>

          <div class="wizard-actions">
            <button class="bk-btn ghost" disabled>上一步</button>
            <button class="bk-btn primary" @click="step = 2">下一步</button>
          </div>
        </template>

        <!-- 步骤 2：数据存哪里 -->
        <template v-else-if="step === 2">
          <div class="wizard-head">
            <h2>你的数据存在哪里？</h2>
            <p>策略、模拟盘记录和复盘都需要存下来；可以先存在本机，以后登录账号再决定是否同步到云端。</p>
          </div>

          <div class="option-grid">
            <button class="option" :class="{ sel: storage === 'local' }" @click="storage = 'local'">
              <div class="opt-top">
                <span class="opt-icon">
                  <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="3" y="4" width="18" height="16" rx="2" /><path d="M8 20v-4h8v4" /></svg>
                </span>
                <h3>存在这台电脑</h3>
                <span class="rec">推荐</span>
              </div>
              <p>数据保存在本机文件，断网也能用；不会自动上传到任何服务器。</p>
              <div class="opt-cta">存在本机 →</div>
            </button>

            <button class="option" :class="{ sel: storage === 'cloud' }" @click="storage = 'cloud'">
              <div class="opt-top">
                <span class="opt-icon">
                  <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M17.5 18a4.5 4.5 0 0 0 .4-8.98A6 6 0 0 0 6.7 8.6 4 4 0 0 0 7 18h10.5z" /></svg>
                </span>
                <h3>登录后存云端</h3>
              </div>
              <p>登录账号后可把策略和记录存到云端，多台设备可查看；云端运行、远程监控都开放，客户端不收费。</p>
              <div class="opt-cta">登录后再同步 →</div>
            </button>
          </div>

          <div class="wizard-actions">
            <button class="bk-btn ghost" @click="step = 1">上一步</button>
            <button class="bk-btn primary" @click="step = 3">下一步</button>
          </div>
        </template>

        <!-- 步骤 3：准备就绪 -->
        <template v-else>
          <div class="done-hero">
            <span class="badge">
              <svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M5 13l4 4L19 7" /></svg>
            </span>
            <div>
              <h2>准备就绪</h2>
              <p>{{ doneText }}；{{ storageText }}。下面是今天可以先看看的三件事。</p>
            </div>
          </div>

          <div class="todo-preview">
            <div class="tp"><span class="tp-no">1</span><b>先确认一条买入建议</b><span>看不明白就先点「再想想」</span></div>
            <div class="tp"><span class="tp-no">2</span><b>检查持仓是不是单只偏重</b><span>占比超过三成会提醒</span></div>
            <div class="tp"><span class="tp-no">3</span><b>让 AI 写一个示例策略</b><span>再用历史行情跑一遍回测</span></div>
          </div>

          <div class="wizard-actions">
            <button class="bk-btn ghost" @click="step = 2">上一步</button>
            <button class="bk-btn primary" @click="finish">进入我的工作台</button>
          </div>

          <p class="foot-note">模拟盘盈亏不涉及真实资金；行情与策略结论都在本机计算。</p>
        </template>
      </div>
    </div>
  </div>
</template>

<style scoped>
.wizard-page {
  min-height: 100vh;
  background: var(--kk-bg-content);
  background-image: linear-gradient(var(--kk-a-w-018) 1px, transparent 1px),
    linear-gradient(90deg, var(--kk-a-w-018) 1px, transparent 1px);
  background-size: 48px 48px;
  padding: 26px 20px 44px;
  overflow-y: auto;
}
.wizard-frame {
  max-width: 1120px;
  margin: 0 auto;
  background: var(--kk-bg-card);
  border: 1px solid var(--kk-border);
  border-radius: var(--kk-radius-lg);
  box-shadow: 0 30px 80px var(--kk-a-b-450);
  min-height: calc(100vh - 70px);
  display: flex;
  flex-direction: column;
  overflow: hidden;
}
.titlebar {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 12px 18px;
  border-bottom: 1px solid var(--kk-border);
}
.dot {
  width: 10px;
  height: 10px;
  border-radius: 50%;
  background: var(--kk-border);
}
.brand {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-left: 6px;
}
.brand-mark {
  width: 28px;
  height: 28px;
  border: 1px solid var(--kk-a-brand-340);
  border-radius: var(--kk-radius-chip);
  display: grid;
  place-items: center;
  color: var(--kk-brand);
  font-family: var(--kk-font-mono);
  font-size: var(--kk-font-size-2xs);
}
.brand b {
  font-size: var(--kk-font-size-dense-lg);
}
.spacer {
  flex: 1;
}
.mode-pill {
  font-size: var(--kk-font-size-dense-sm);
  color: var(--kk-text-secondary);
  border: 1px solid var(--kk-border);
  border-radius: var(--kk-radius-pill);
  padding: 3px 10px;
}
.skip {
  min-height: 30px;
  padding: 0 10px;
  font-size: var(--kk-font-size-sm);
}
.wizard-body {
  flex: 1;
  padding: 30px 34px 40px;
  overflow-y: auto;
}
.steps {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 28px;
  max-width: 480px;
}
.step {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: var(--kk-font-size-dense-md);
  color: var(--kk-text-tertiary);
  white-space: nowrap;
}
.step .n {
  width: 24px;
  height: 24px;
  border-radius: 50%;
  border: 1px solid var(--kk-border);
  display: grid;
  place-items: center;
  font-family: var(--kk-font-mono);
  font-size: var(--kk-font-size-sm);
}
.step.on {
  color: var(--kk-text-primary);
}
.step.on .n {
  background: var(--kk-brand);
  color: var(--kk-text-on-primary);
  border-color: var(--kk-brand);
  font-weight: 600;
}
.step.done .n {
  background: var(--kk-a-brand-120);
  color: var(--kk-brand);
  border-color: var(--kk-a-brand-340);
}
.step-line {
  flex: 1;
  height: 1px;
  background: var(--kk-border);
  min-width: 18px;
}
.wizard-head {
  max-width: 580px;
  margin-bottom: 22px;
}
.wizard-head h2 {
  font-size: var(--kk-font-size-2xl);
  font-weight: 600;
  margin: 0 0 8px;
  color: var(--kk-text-primary);
}
.wizard-head p {
  margin: 0;
  color: var(--kk-text-secondary);
  font-size: var(--kk-font-size-dense-lg);
}
.option-grid {
  display: grid;
  grid-template-columns: 1fr;
  gap: 14px;
  max-width: 660px;
}
@media (min-width: 820px) {
  .option-grid {
    grid-template-columns: 1fr 1fr;
  }
}
.option {
  border: 1px solid var(--kk-border);
  border-radius: var(--kk-radius-panel);
  padding: 20px;
  background: var(--kk-bg-hover);
  cursor: pointer;
  display: flex;
  flex-direction: column;
  gap: 10px;
  text-align: left;
  color: var(--kk-text-primary);
  font-family: inherit;
  transition: border-color 0.15s, background 0.15s;
}
.option:hover {
  border-color: var(--kk-border);
}
.option.sel {
  border-color: var(--kk-a-brand-340);
  background: var(--kk-a-brand-120);
}
.opt-top {
  display: flex;
  align-items: center;
  gap: 10px;
}
.opt-icon {
  width: 38px;
  height: 38px;
  border-radius: var(--kk-radius-card-sm);
  background: var(--kk-bg-content);
  border: 1px solid var(--kk-border);
  display: grid;
  place-items: center;
  color: var(--kk-brand);
  flex: none;
}
.option h3 {
  font-size: var(--kk-font-size-dense-xl);
  margin: 0;
}
.rec {
  font-size: var(--kk-font-size-xs);
  color: var(--kk-brand);
  border: 1px solid var(--kk-a-brand-340);
  border-radius: var(--kk-radius-half);
  padding: 1px 6px;
}
.option p {
  margin: 0;
  font-size: var(--kk-font-size-dense-md);
  color: var(--kk-text-secondary);
}
.opt-cta {
  font-size: var(--kk-font-size-body);
  color: var(--kk-brand);
  margin-top: 2px;
}
.advanced {
  max-width: 660px;
  margin-top: 18px;
  border: 1px dashed var(--kk-border);
  border-radius: var(--kk-radius-md);
}
.advanced summary {
  cursor: pointer;
  padding: 12px 16px;
  font-size: var(--kk-font-size-dense-md);
  color: var(--kk-text-tertiary);
  list-style: none;
}
.advanced summary::before {
  content: "▸ ";
  color: var(--kk-brand);
}
.advanced[open] summary::before {
  content: "▾ ";
}
.adv-body {
  padding: 0 16px 14px;
  font-size: var(--kk-font-size-dense-md);
  color: var(--kk-text-secondary);
}
.adv-row {
  display: flex;
  gap: 10px;
  padding: 8px 0;
  border-top: 1px solid var(--kk-border);
}
.adv-row b {
  color: var(--kk-text-primary);
  font-weight: 500;
  min-width: 88px;
}
.wizard-actions {
  display: flex;
  gap: 12px;
  margin-top: 28px;
  max-width: 660px;
  align-items: center;
}
.done-hero {
  display: flex;
  gap: 16px;
  align-items: flex-start;
  margin-bottom: 22px;
  max-width: 660px;
}
.done-hero .badge {
  width: 52px;
  height: 52px;
  border-radius: var(--kk-radius-panel);
  background: var(--kk-a-brand-120);
  border: 1px solid var(--kk-a-brand-340);
  display: grid;
  place-items: center;
  color: var(--kk-brand);
  flex: none;
}
.done-hero h2 {
  font-size: var(--kk-font-size-2xl);
  margin: 0 0 6px;
  color: var(--kk-text-primary);
}
.done-hero p {
  margin: 0;
  color: var(--kk-text-secondary);
  font-size: var(--kk-font-size-dense-lg);
}
.todo-preview {
  display: flex;
  flex-direction: column;
  gap: 10px;
  margin: 18px 0;
  max-width: 660px;
}
.todo-preview .tp {
  display: flex;
  gap: 12px;
  align-items: center;
  background: var(--kk-bg-hover);
  border: 1px solid var(--kk-border);
  border-radius: var(--kk-radius-md);
  padding: 14px 16px;
}
.tp .tp-no {
  font-family: var(--kk-font-mono);
  color: var(--kk-brand);
  font-size: var(--kk-font-size-sm);
  flex: none;
  width: 22px;
}
.tp b {
  font-size: var(--kk-font-size-dense-lg);
  color: var(--kk-text-primary);
}
.tp span {
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-secondary);
  margin-left: auto;
  text-align: right;
}
.foot-note {
  margin-top: 22px;
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-tertiary);
}
</style>
