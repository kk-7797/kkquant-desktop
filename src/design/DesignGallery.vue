<script setup lang="ts">
/**
 * DesignGallery —— 组件画廊评审对照页（B3-7）。
 *
 * 仅开发态（路由在 import.meta.env.DEV 下注册，不进菜单、不进生产包）：
 * 把设计令牌、按钮层级、业务组件与图表卡状态集中在一页，供视觉验收与新页对照。
 * 所有色值/尺寸均从 tokens.scss 对应令牌读取，页面内不硬编码 hex。
 */
import { onMounted, onUnmounted, reactive, ref } from 'vue'
import { themeManager, type Theme, type ThemeMode } from '@/utils/themeManager'
import PageCard from '@/components/business/PageCard.vue'
import ChartCard from '@/components/business/ChartCard.vue'
import StatCard from '@/components/business/StatCard.vue'
import MetricCard from '@/components/business/MetricCard.vue'
import StatusTag from '@/components/business/StatusTag.vue'
import PnlText from '@/components/business/PnlText.vue'
import NumberCell from '@/components/business/NumberCell.vue'
import TickerCell from '@/components/business/TickerCell.vue'
import DataTable from '@/components/business/DataTable.vue'

const theme = ref<Theme>(themeManager.theme)
let originalMode: ThemeMode = 'system'

onMounted(() => {
  originalMode = themeManager.mode
  resolveTokenColors()
})

onUnmounted(() => {
  // 画廊只改当前预览，不污染用户在设置里保存的主题偏好
  themeManager.setMode(originalMode)
})

function applyTheme(value: string | number | boolean | undefined) {
  if (value !== 'dark' && value !== 'ink' && value !== 'light') return
  theme.value = value
  themeManager.setTheme(theme.value)
  resolveTokenColors()
}

/** 颜色令牌：运行时从 computed style 读取，保证与当前主题一致 */
interface ColorToken {
  name: string
  label: string
  onDark?: boolean
}

const colorGroups: Array<{ title: string; tokens: ColorToken[] }> = [
  {
    title: '语义功能色',
    tokens: [
      { name: '--kk-color-primary', label: 'primary' },
      { name: '--kk-color-success', label: 'success' },
      { name: '--kk-color-warning', label: 'warning' },
      { name: '--kk-color-danger', label: 'danger' },
      { name: '--kk-color-primary-50', label: 'primary-50（浅底）', onDark: true }
    ]
  },
  {
    title: '金融语义色（红涨绿跌）',
    tokens: [
      { name: '--kk-finance-up', label: 'up 涨' },
      { name: '--kk-finance-down', label: 'down 跌' },
      { name: '--kk-finance-warn', label: 'warn 预警' }
    ]
  },
  {
    title: '文本层级',
    tokens: [
      { name: '--kk-text-primary', label: 'primary' },
      { name: '--kk-text-secondary', label: 'secondary' },
      { name: '--kk-text-muted', label: 'muted' },
      { name: '--kk-text-accent', label: 'accent' }
    ]
  },
  {
    title: '背景层级',
    tokens: [
      { name: '--kk-bg-content', label: 'content', onDark: true },
      { name: '--kk-bg-card', label: 'card' },
      { name: '--kk-bg-card-hover', label: 'card-hover' },
      { name: '--kk-bg-sunken', label: 'sunken', onDark: true },
      { name: '--kk-bg-sidebar', label: 'sidebar', onDark: true }
    ]
  }
]

const colorValues = reactive<Record<string, string>>({})

function resolveTokenColors() {
  const root = getComputedStyle(document.documentElement)
  colorGroups.forEach((group) => {
    group.tokens.forEach((token) => {
      colorValues[token.name] = root.getPropertyValue(token.name).trim() || '—'
    })
  })
}

/** 间距 / 圆角 / 字号 / 阴影令牌（样例尺寸由令牌驱动） */
const spacingTokens = [
  { name: '--kk-spacing-xs', label: 'xs 4' },
  { name: '--kk-spacing-sm', label: 'sm 8' },
  { name: '--kk-spacing-md', label: 'md 16' },
  { name: '--kk-spacing-lg', label: 'lg 24' },
  { name: '--kk-spacing-xl', label: 'xl 32' }
]

const radiusTokens = [
  { name: '--kk-radius-sm', label: 'sm 10' },
  { name: '--kk-radius-md', label: 'md 14' },
  { name: '--kk-radius-lg', label: 'lg 18' },
  { name: '--kk-radius-xl', label: 'xl 22' }
]

const fontSizeTokens = [
  { name: '--kk-font-size-2xs', label: '2xs 10' },
  { name: '--kk-font-size-xs', label: 'xs 11' },
  { name: '--kk-font-size-sm', label: 'sm 12' },
  { name: '--kk-font-size-base', label: 'base 14' },
  { name: '--kk-font-size-lg', label: 'lg 16' },
  { name: '--kk-font-size-xl', label: 'xl 18' },
  { name: '--kk-font-size-2xl', label: '2xl 22' }
]

const shadowTokens = [
  { name: '--kk-shadow-sm', label: 'sm' },
  { name: '--kk-shadow-card', label: 'card' },
  { name: '--kk-shadow-md', label: 'md' },
  { name: '--kk-shadow-lg', label: 'lg' },
  { name: '--kk-shadow-button', label: 'button' },
  { name: '--kk-shadow-window', label: 'window' }
]

interface GalleryRow {
  code: string
  name: string
  status: string
  pnl: number
}

const tableRows: GalleryRow[] = [
  { code: '600519', name: '贵州茅台', status: 'RUNNING', pnl: 3.42 },
  { code: '000858', name: '五粮液', status: 'RUNNING', pnl: -1.18 },
  { code: '300750', name: '宁德时代', status: 'STOPPED', pnl: 0 }
]

const statusMap: Record<string, { text: string; tone: 'ok' | 'warn' | 'error' | 'muted' }> = {
  RUNNING: { text: '运行中', tone: 'ok' },
  STOPPED: { text: '已停止', tone: 'muted' }
}
</script>

<template>
  <main class="gallery">
    <header class="gallery__header">
      <div>
        <p class="gallery__eyebrow">DESIGN SYSTEM · 仅开发态</p>
        <h1>组件画廊</h1>
        <p class="gallery__desc">
          集中对照设计令牌、按钮层级与业务组件；切换主题可检查三套配色对比度。路由仅在 DEV 注册，不进菜单、不进生产包。
        </p>
      </div>
      <el-radio-group :model-value="theme" size="small" @change="applyTheme">
        <el-radio-button label="dark">深色</el-radio-button>
        <el-radio-button label="ink">黑金</el-radio-button>
        <el-radio-button label="light">浅色</el-radio-button>
      </el-radio-group>
    </header>

    <!-- 色彩令牌 -->
    <section v-for="group in colorGroups" :key="group.title" class="gallery__section">
      <h2>{{ group.title }}</h2>
      <div class="swatch-grid">
        <div v-for="token in group.tokens" :key="token.name" class="swatch">
          <div
            class="swatch__chip"
            :class="{ 'swatch__chip--light': token.onDark }"
            :style="{ background: colorValues[token.name] }"
          />
          <div class="swatch__meta">
            <span class="swatch__label">{{ token.label }}</span>
            <code>{{ token.name }}</code>
            <code class="swatch__value">{{ colorValues[token.name] }}</code>
          </div>
        </div>
      </div>
    </section>

    <!-- 间距 / 圆角 / 字号 / 阴影 -->
    <section class="gallery__section">
      <h2>间距阶梯</h2>
      <div class="sample-row">
        <div v-for="t in spacingTokens" :key="t.name" class="sample-block">
          <div class="sample-block__box sample-block__box--spacing" :style="{ width: `var(${t.name})` }" />
          <code>{{ t.label }}</code>
        </div>
      </div>

      <h2>圆角阶梯</h2>
      <div class="sample-row">
        <div v-for="t in radiusTokens" :key="t.name" class="sample-block">
          <div class="sample-block__box" :style="{ borderRadius: `var(${t.name})` }" />
          <code>{{ t.label }}</code>
        </div>
      </div>

      <h2>字号阶梯</h2>
      <div class="sample-row">
        <div v-for="t in fontSizeTokens" :key="t.name" class="sample-block">
          <div class="sample-block__text" :style="{ fontSize: `var(${t.name})` }">Aa 净值</div>
          <code>{{ t.label }}</code>
        </div>
      </div>

      <h2>层级阴影</h2>
      <div class="sample-row">
        <div v-for="t in shadowTokens" :key="t.name" class="sample-block">
          <div class="sample-block__box sample-block__box--shadow" :style="{ boxShadow: `var(${t.name})` }" />
          <code>{{ t.label }}</code>
        </div>
      </div>
    </section>

    <!-- 按钮层级 -->
    <section class="gallery__section">
      <h2>按钮 · 变体与层级</h2>
      <div class="gallery__row">
        <el-button type="primary">主行动（primary）</el-button>
        <el-button>次行动（plain）</el-button>
        <el-button type="primary" plain>描边主按钮</el-button>
        <el-button plain>描边次按钮</el-button>
        <el-button type="primary" text>文字按钮</el-button>
        <el-button type="primary" link>行内操作（link）</el-button>
        <el-button type="danger">危险操作</el-button>
        <el-button type="danger" plain>危险 · 描边</el-button>
      </div>
      <div class="gallery__row">
        <el-button type="primary" size="large">大号 40px</el-button>
        <el-button type="primary">默认 32px</el-button>
        <el-button type="primary" size="small">小号 28px</el-button>
        <el-button type="primary" link>行内 22px</el-button>
      </div>
      <div class="gallery__row">
        <el-button type="primary">默认</el-button>
        <el-button type="primary" disabled>禁用</el-button>
        <el-button type="primary" loading>加载中</el-button>
        <el-button type="primary" link disabled>行内 · 禁用</el-button>
        <el-button type="primary" link loading>行内 · 加载中</el-button>
      </div>
      <p class="gallery__hint">每页至多一个实心主行动；危险操作须二次确认；提交中置 loading 防重复点击。</p>
    </section>

    <!-- 业务组件：指标卡 / 状态 / 盈亏 -->
    <section class="gallery__section">
      <h2>指标卡与状态组件</h2>
      <div class="card-grid">
        <StatCard label="账户余额" :value="128436.5" :decimals="2" />
        <StatCard label="在仓盈亏" :value="3420.8" status="up" :decimals="2" />
        <StatCard label="今日回撤" :value="-1.18" status="down" :decimals="2" unit="%" />
        <StatCard label="今日盈亏" :value="null" nullable />
        <MetricCard label="夏普比率" :value="1.62" status="success" :decimals="2" />
        <MetricCard label="最大回撤" :value="-8.4" status="warning" :decimals="2" unit="%" />
      </div>

      <div class="gallery__row gallery__row--align-top">
        <StatusTag text="运行中" tone="ok" />
        <StatusTag text="预警" tone="warn" />
        <StatusTag text="异常" tone="error" />
        <StatusTag text="已停止" tone="muted" />
      </div>

      <div class="gallery__row">
        <PnlText :value="3420.8" mode="amount" />
        <PnlText :value="3.42" mode="rate" />
        <PnlText :value="-1.18" mode="rate" />
        <PnlText :value="null" mode="amount" />
        <NumberCell :value="128436.5" :decimals="2" />
        <NumberCell :value="null" :decimals="2" />
        <TickerCell code="600519" name="贵州茅台" market="SH" />
        <TickerCell code="300750" name="宁德时代" market="SZ" />
      </div>
      <p class="gallery__hint">盈亏涨跌走 PnlText；数值右对齐等宽走 NumberCell；缺值统一显示占位语，不补 0。</p>
    </section>

    <!-- 卡片与图表卡 -->
    <section class="gallery__section">
      <h2>卡片结构与图表卡三态</h2>
      <PageCard title="PageCard 示例" description="标题 + 描述 + 操作槽；正文走默认槽">
        <p class="gallery__hint">卡片头结构见规范 §3.3；圆角 --kk-radius-md，阴影 --kk-shadow-card。</p>
      </PageCard>

      <div class="card-grid">
        <ChartCard title="收益曲线" description="正常态：图表区占位">
          <div class="chart-placeholder">ECharts 图表示例在业务页接入</div>
        </ChartCard>
        <ChartCard title="加载态" loading />
        <ChartCard title="空态" empty empty-text="暂无净值数据" />
        <ChartCard title="错误态" error="行情源连接失败" />
      </div>
    </section>

    <!-- 表格基座 -->
    <section class="gallery__section">
      <h2>表格基座（DataTable · compact 密度）</h2>
      <DataTable :data="tableRows" density="compact" stripe border>
        <el-table-column type="index" label="#" width="50" />
        <el-table-column prop="code" label="代码" width="100">
          <template #default="{ row }">
            <TickerCell :code="row.code" :name="row.name" />
          </template>
        </el-table-column>
        <el-table-column label="状态" width="110">
          <template #default="{ row }">
            <StatusTag :status="row.status" :map="statusMap" />
          </template>
        </el-table-column>
        <el-table-column label="收益率" width="120" align="right">
          <template #default="{ row }">
            <PnlText :value="row.pnl" mode="rate" />
          </template>
        </el-table-column>
      </DataTable>
      <p class="gallery__hint">comfortable 行高 48px、compact 36px；数值列右对齐，状态走 StatusTag，盈亏走 PnlText。</p>
    </section>
  </main>
</template>

<style scoped>
.gallery {
  min-height: 100vh;
  padding: 32px;
  background: var(--kk-bg-content);
  color: var(--kk-text-primary);
  font-family: var(--kk-font-family-base);
}

.gallery__header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: var(--kk-spacing-lg);
  padding-bottom: var(--kk-spacing-lg);
  border-bottom: 1px solid var(--kk-border-divider);
}

.gallery__eyebrow {
  margin-bottom: var(--kk-spacing-xs);
  color: var(--kk-text-accent);
  font-size: var(--kk-font-size-xs);
  font-weight: var(--kk-button-font-weight);
  letter-spacing: 0.12em;
}

.gallery h1 {
  font-size: var(--kk-font-size-2xl);
  line-height: 1.3;
}

.gallery__desc {
  margin-top: var(--kk-spacing-sm);
  color: var(--kk-text-secondary);
  font-size: var(--kk-font-size-sm);
}

.gallery__section {
  margin-top: var(--kk-spacing-lg);
  padding: var(--kk-spacing-lg);
  border: 1px solid var(--kk-border-card);
  border-radius: var(--kk-radius-md);
  background: var(--kk-bg-card);
}

.gallery__section h2 {
  margin-bottom: var(--kk-spacing-md);
  font-size: var(--kk-font-size-lg);
  font-weight: var(--kk-button-font-weight);
}

.gallery__row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--kk-spacing-md);
}

.gallery__row--align-top {
  margin-top: var(--kk-spacing-md);
  align-items: flex-start;
}

.gallery__row + .gallery__row {
  margin-top: var(--kk-spacing-md);
}

.gallery__hint {
  margin-top: var(--kk-spacing-md);
  color: var(--kk-text-muted);
  font-size: var(--kk-font-size-xs);
}

.swatch-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(180px, 1fr));
  gap: var(--kk-spacing-md);
}

.swatch {
  display: flex;
  gap: var(--kk-spacing-sm);
  align-items: center;
}

.swatch__chip {
  width: 44px;
  height: 44px;
  border-radius: var(--kk-radius-sm);
  border: 1px solid var(--kk-border-control);
  flex-shrink: 0;
}

.swatch__chip--light {
  border-color: var(--kk-border-divider);
}

.swatch__meta {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.swatch__label {
  font-size: var(--kk-font-size-sm);
  color: var(--kk-text-primary);
}

.swatch__value {
  color: var(--kk-text-muted);
}

.sample-row {
  display: flex;
  flex-wrap: wrap;
  gap: var(--kk-spacing-md);
  align-items: flex-end;
  margin-bottom: var(--kk-spacing-md);
}

.sample-block {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: var(--kk-spacing-xs);
}

.sample-block__box {
  width: 56px;
  height: 40px;
  background: var(--kk-bg-card-hover);
  border: 1px solid var(--kk-border-control);
}

.sample-block__box--spacing {
  width: 56px;
  height: 16px;
}

.sample-block__box--shadow {
  width: 56px;
  height: 40px;
  background: var(--kk-bg-card);
}

.sample-block__text {
  color: var(--kk-text-primary);
  line-height: 1.4;
}

.sample-block code {
  font-size: var(--kk-font-size-xs);
  color: var(--kk-text-muted);
}

.card-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));
  gap: var(--kk-spacing-md);
}

.card-grid + .card-grid {
  margin-top: var(--kk-spacing-md);
}

.chart-placeholder {
  display: flex;
  align-items: center;
  justify-content: center;
  height: 180px;
  border: 1px dashed var(--kk-border-control);
  border-radius: var(--kk-radius-sm);
  color: var(--kk-text-muted);
  font-size: var(--kk-font-size-sm);
}

code {
  color: var(--kk-text-accent);
  font-family: var(--kk-font-mono);
}
</style>
