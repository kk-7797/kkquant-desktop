/**
 * 交易日历快照的来源与同步结果文案。
 *
 * 后端有两条来源：网关日历（官方口径）与上证指数日线反推（指数不停牌，日期序列就是交易日）。
 * 两种来源混在一份快照里也要说清楚——否则界面上「来源 index.kline:SH.000001」这种字符串
 * 没法解释它意味着什么，用户会以为那是网关的名字。
 */
import type {
  DataCalendarResponse,
  DataCalendarSourceKind,
  DataCalendarSync
} from '../api/modules/data-capability'

const INDEX_PREFIX = 'index.kline'

function normalizeKind(
  kind: DataCalendarSourceKind | null | undefined,
  sources: { source: string }[],
  rawSource: string | null | undefined
): DataCalendarSourceKind | null {
  if (kind) return kind
  const names = sources.length ? sources.map((s) => s.source) : rawSource ? [rawSource] : []
  if (!names.length) return null
  const kinds = new Set(names.map((s) => (s.startsWith(INDEX_PREFIX) ? 'index' : 'gateway')))
  return kinds.size > 1 ? 'mixed' : (kinds.values().next().value as DataCalendarSourceKind)
}

/** 一行来源说明：单源写清是哪条来源，混源列出各自的覆盖天数。 */
export function calendarSourceLabel(
  info: Pick<DataCalendarResponse, 'snapshot' | 'sourceKind'> | null | undefined
): string {
  if (!info?.snapshot?.days) return '—'
  const sources = info.snapshot.sources ?? []
  const kind = normalizeKind(info.sourceKind, sources, info.snapshot.source)
  if (!kind) return info.snapshot.source || '—'
  if (kind === 'mixed') {
    return `混源（${sources.map((s) => `${s.source} ${s.days} 天`).join('、')}）`
  }
  if (kind === 'index') {
    const raw = info.snapshot.source || sources[0]?.source || ''
    return raw ? `上证指数日线反推（${raw}）` : '上证指数日线反推'
  }
  return `本地网关日历（${info.snapshot.source || 'fqgate'}）`
}

/** 「同步日历」的结果提示：成功也要说清这份是哪来的。 */
export function calendarSyncOutcome(
  sync: DataCalendarSync | null | undefined
): { tone: 'success' | 'warning'; text: string } {
  if (!sync) return { tone: 'warning', text: '没取到交易日历，保持现有快照不变' }
  if (!sync.ok) {
    return { tone: 'warning', text: sync.error || '没取到交易日历，保持现有快照不变' }
  }
  const span = `${sync.start} ~ ${sync.end}`
  const tail = holidayTail(sync)
  if (sync.derived) {
    return {
      tone: 'success',
      text: `交易日历已按上证指数日线反推：${sync.written} 天（${span}）；网关日历不可用${
        sync.priorError ? `（${sync.priorError}）` : ''
      }${tail}`
    }
  }
  return {
    tone: 'success',
    text: `交易日历已更新：${sync.written} 天（${span}）${tail}`
  }
}

/** 顺带导出的节假日：说清改了几条，跳过时也说原因（不静默）。 */
function holidayTail(sync: DataCalendarSync): string {
  const holidays = sync.holidays
  if (!holidays) return ''
  if (!holidays.ok) return `；节假日文件未改动（${holidays.reason || '没有可用日历'}）`
  const parts = [`+${holidays.added ?? 0}`, `−${holidays.removed ?? 0}`]
  const until = holidays.judgedUntil ? `，判到 ${holidays.judgedUntil}` : ''
  return `；节假日文件 ${parts.join(' / ')} 天${until}`
}
