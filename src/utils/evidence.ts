/**
 * 证据链渲染规则（W3-2）。
 *
 * 硬规则：**没有来源与时间的数字不上屏**。
 *
 * 为什么这么严：一条建议里最容易骗人的就是裸数字——「回测收益 12.4%」既没说
 * 在哪个策略上跑、也没说哪段时间，读者只能选择相信或不信。宁可不显示，
 * 也不给一个无法核对来路的数字；缺了什么要明说缺什么，而不是悄悄省略。
 *
 * 来源与时间的认定：
 * - 行情类：价格必须有报价时间戳，来源记为「行情快照」；
 * - 回测类：必须有产出它的策略/文件，以及样本区间或生成时间；
 * - 信号类：必须有策略 id 与信号时间；
 * - 其它对象：含数字时必须自带 source（或 strategy/file/by 等）与任一 time 字段；
 * - 纯字符串/布尔值不要求来源（它本身就是"谁改的、改成了什么"这类事实）。
 */

export interface EvidenceRow {
  key: string
  label: string
  /** 展示值，已格式化（百分比/整数/文本） */
  value: string
  source: string
  time: string
}

export interface EvidenceHidden {
  key: string
  label: string
  reason: string
}

export interface EvidenceView {
  rows: EvidenceRow[]
  hidden: EvidenceHidden[]
  /** 完全没有证据链时的说明，有证据链则为空 */
  emptyNote: string
}

const TIME_KEYS = ['time', 'ts', 'as_of', 'timestamp', 'bar_time', 'generated_at', 'updated_at', 'trade_time', 'quote_time']
const SOURCE_KEYS = ['source', 'by', 'producer', 'strategy', 'strategy_id', 'file', 'engine', 'origin']

const LABELS: Record<string, string> = {
  quote: '行情快照',
  price: '参考价',
  last_price: '最新价',
  backtest: '回测样本',
  backtest_return: '回测收益',
  sample: '样本数',
  signal: '模拟信号',
  strategy_id: '策略',
  revised_from: '改量来源',
  qty_before: '改量前数量',
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function num(value: unknown): number | null {
  if (typeof value === 'number' && Number.isFinite(value)) return value
  if (typeof value === 'string' && value.trim() !== '' && Number.isFinite(Number(value))) {
    return Number(value)
  }
  return null
}

function text(value: unknown): string {
  return typeof value === 'string' ? value.trim() : ''
}

function firstText(obj: Record<string, unknown>, keys: string[]): string {
  for (const key of keys) {
    const hit = text(obj[key])
    if (hit) return hit
  }
  return ''
}

function fmtTime(raw: string): string {
  return raw ? raw.replace('T', ' ').slice(0, 16) : ''
}

/** 把数字格式化成可读值：百分比统一两位小数，其余去掉多余小数 */
function fmtNum(value: number, suffix = ''): string {
  const body = Number.isInteger(value) ? String(value) : value.toFixed(2)
  return `${body}${suffix}`
}

function hasNumber(obj: unknown): boolean {
  if (num(obj) !== null) return true
  if (Array.isArray(obj)) return obj.some(hasNumber)
  if (isRecord(obj)) return Object.values(obj).some(hasNumber)
  return false
}

function labelOf(key: string): string {
  return LABELS[key] ?? key
}

/** 行情：价格 + 报价时间才成立；来源固定记为行情快照 */
function quoteRow(obj: Record<string, unknown>): EvidenceRow | null {
  const price = num(obj.price) ?? num(obj.last) ?? num(obj.last_price)
  const time = fmtTime(firstText(obj, TIME_KEYS))
  if (price === null || !time) return null
  return {
    key: 'quote',
    label: '行情快照',
    value: fmtNum(price),
    source: text(obj.source) || '行情快照',
    time,
  }
}

/** 回测：必须有产出方（策略/文件）与时间口径（区间或生成时间） */
function backtestRow(obj: Record<string, unknown>): EvidenceRow | null {
  const source = firstText(obj, SOURCE_KEYS)
  const time = fmtTime(firstText(obj, TIME_KEYS)) || text(obj.period) || text(obj.range)
  if (!source || !time) return null
  const samples = num(obj.samples) ?? num(obj.sample) ?? num(obj.count)
  const ret = num(obj.return) ?? num(obj.return_pct) ?? num(obj.backtest_return)
  const parts: string[] = []
  if (samples !== null) parts.push(`${fmtNum(samples)} 个样本`)
  if (ret !== null) parts.push(`${ret > 0 ? '+' : ''}${ret.toFixed(2)}%`)
  if (!parts.length) return null
  return {
    key: 'backtest',
    label: '回测样本',
    value: parts.join(' · '),
    source,
    time,
  }
}

/** 信号：策略 + 信号时间 + 动作，三者缺一不渲染 */
function signalRow(obj: Record<string, unknown>): EvidenceRow | null {
  const source = firstText(obj, ['strategy', 'strategy_id', 'source', 'engine'])
  const time = fmtTime(firstText(obj, TIME_KEYS))
  const action = text(obj.action) || text(obj.side)
  if (!source || !time) return null
  return {
    key: 'signal',
    label: '模拟信号',
    value: action || '已触发',
    source,
    time,
  }
}

/**
 * 组装证据链视图。未知结构一律走"含数字必须有来源与时间"的兜底规则。
 */
export function evidenceView(evidence: Record<string, unknown> | null | undefined): EvidenceView {
  const rows: EvidenceRow[] = []
  const hidden: EvidenceHidden[] = []

  if (!evidence || Object.keys(evidence).length === 0) {
    return {
      rows,
      hidden,
      emptyNote: '生成时未附证据链：这条建议无法追溯到行情、回测样本或信号，只能当作判断本身看。',
    }
  }

  for (const [key, raw] of Object.entries(evidence)) {
    if (raw === null || raw === undefined || raw === '') continue

    if (isRecord(raw)) {
      const shapes = ['quote', 'backtest', 'backtest_result', 'signal']
      if (shapes.includes(key)) {
        const adapted = key === 'quote'
          ? quoteRow(raw)
          : key === 'signal'
            ? signalRow(raw)
            : backtestRow(raw)
        if (adapted) {
          rows.push(adapted)
        } else {
          // 认得出形状但证据不全：明说缺什么，不降级成"看起来像证据"的文本
          const missing = [
            !firstText(raw, SOURCE_KEYS) && key !== 'quote' ? '来源' : '',
            !firstText(raw, TIME_KEYS) && !text(raw.period) && !text(raw.range) ? '时间' : '',
          ].filter(Boolean).join('、')
          hidden.push({
            key,
            label: labelOf(key),
            reason: missing ? `缺${missing}，未展示` : '证据字段不足，未展示',
          })
        }
        continue
      }
      // 兜底：对象里有数字就必须自带来源与时间
      const source = firstText(raw, SOURCE_KEYS)
      const time = fmtTime(firstText(raw, TIME_KEYS))
      if (hasNumber(raw)) {
        if (!source || !time) {
          const missing = [!source ? '来源' : '', !time ? '时间' : ''].filter(Boolean).join('、')
          hidden.push({ key, label: labelOf(key), reason: `缺${missing}，数字未展示` })
          continue
        }
        rows.push({
          key,
          label: labelOf(key),
          value: Object.entries(raw)
            .filter(([, v]) => num(v) !== null)
            .map(([k, v]) => `${k} ${fmtNum(num(v) as number)}`)
            .join(' · '),
          source,
          time,
        })
        continue
      }
      // 不含数字的对象按文本展开
      rows.push({
        key,
        label: labelOf(key),
        value: Object.entries(raw)
          .map(([k, v]) => `${k} ${typeof v === 'string' ? v : JSON.stringify(v)}`)
          .join(' · '),
        source,
        time,
      })
      continue
    }

    const numeric = num(raw)
    if (numeric !== null) {
      // 顶层裸数字：没有可核对的来源与时间，一律不渲染
      hidden.push({ key, label: labelOf(key), reason: '缺来源或时间，数字未展示' })
      continue
    }

    rows.push({
      key,
      label: labelOf(key),
      value: typeof raw === 'string' ? raw : JSON.stringify(raw),
      source: firstText(evidence, SOURCE_KEYS),
      time: '',
    })
  }

  return { rows, hidden, emptyNote: '' }
}
