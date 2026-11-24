/**
 * P0 告警轮询 + 桌面通知（W4-1）。
 *
 * 规则：
 * 1. **只有 P0 弹桌面通知**：P1 进中心、P2 进简报，弹窗多了必然被无视；
 * 2. **同一 alert_id 只通知一次**：巡检每 30s 会重复写库，不记 id 会变成骚扰；
 * 3. 通知发不出去不是错误，但必须把状态亮出来（denied / unavailable），
 *    否则用户以为"P0 会提醒我"，实际什么都没弹。
 */
import { onMounted, onUnmounted, ref } from 'vue'
import {
  ackLocalAlert,
  ackLocalAlertGroup,
  listLocalAlerts,
  type LocalAlert,
} from '@/api/modules/local'
import { notifyDesktop, type NotifyResult } from '@/utils/desktop-notify'

const SEEN_KEY = 'kk.p0.notified'
const POLL_MS = 60_000

function loadSeen(): Set<string> {
  try {
    const raw = localStorage.getItem(SEEN_KEY)
    if (!raw) return new Set()
    const parsed = JSON.parse(raw) as unknown
    return Array.isArray(parsed) ? new Set(parsed.filter((x): x is string => typeof x === 'string')) : new Set()
  } catch {
    return new Set()
  }
}

function saveSeen(seen: Set<string>) {
  try {
    // 只留最近 200 个，避免无限增长
    localStorage.setItem(SEEN_KEY, JSON.stringify([...seen].slice(-200)))
  } catch {
    /* 存储不可用不影响告警本身 */
  }
}

export interface P0WatcherOptions {
  fetchP0?: () => Promise<LocalAlert[]>
  notify?: (title: string, body: string) => Promise<NotifyResult>
}

export function useP0Alerts(options: P0WatcherOptions = {}) {
  // dedup=true：同一规则（rule_id + 标的 + 级别）的重复触发折叠成一个事件。
  // 横幅和「告警中心 (N)」的口径必须与通知中心/侧栏 badge 一致，否则同一件事
  // 在四个地方给出四个数字，用户没法判断到底有几件事要处理。
  const fetchP0 = options.fetchP0
    ?? (async () => (await listLocalAlerts({ level: 'P0', acked: false, dedup: true })).items)
  const notify = options.notify ?? notifyDesktop

  const alerts = ref<LocalAlert[]>([])
  const error = ref('')
  const notifyState = ref<NotifyResult | 'unknown'>('unknown')
  const seen = loadSeen()
  let timer: ReturnType<typeof setInterval> | null = null

  async function refresh() {
    try {
      const items = await fetchP0()
      alerts.value = items
      error.value = ''
      const fresh = items.filter((a) => !seen.has(a.id))
      if (fresh.length) {
        // 一次轮询只弹最新一条，避免开屏连弹
        const latest = fresh[fresh.length - 1]
        notifyState.value = await notify(
          `P0 · ${latest.symbol || latest.rule_id}`,
          latest.message,
        )
        for (const alert of fresh) seen.add(alert.id)
        saveSeen(seen)
      }
      return items
    } catch (exc) {
      alerts.value = []
      error.value = exc instanceof Error ? exc.message : String(exc)
      return []
    }
  }

  /**
   * 确认一个事件。dedup 折叠行代表整组：只 ack 最新一条的话，组里其余历史行
   * 仍是未确认，60s 轮询会把同一个事件取回来，横幅永远消不掉——所以有重复时
   * 按 rule_id + 标的 + 级别整组归档。
   */
  async function ack(target: LocalAlert | string) {
    const alert = typeof target === 'string'
      ? alerts.value.find((a) => a.id === target)
      : target
    const id = alert?.id ?? (typeof target === 'string' ? target : '')
    try {
      if (alert && (alert.repeat_count ?? 1) > 1) {
        await ackLocalAlertGroup({
          rule_id: alert.rule_id,
          symbol: alert.symbol,
          level: alert.level,
        })
      } else {
        await ackLocalAlert(id)
      }
      alerts.value = alerts.value.filter((a) => a.id !== id)
      return true
    } catch (exc) {
      error.value = `确认告警失败：${exc instanceof Error ? exc.message : String(exc)}`
      return false
    }
  }

  function stop() {
    if (timer !== null) {
      clearInterval(timer)
      timer = null
    }
  }

  onMounted(() => {
    void refresh()
    timer = setInterval(() => void refresh(), POLL_MS)
  })

  onUnmounted(stop)

  return { alerts, error, notifyState, refresh, ack, stop }
}
