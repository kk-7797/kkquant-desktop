import { invoke, isTauri } from './useTauri'

export function useTray() {
  async function sendNotification(title: string, body: string): Promise<void> {
    if (!isTauri()) {
      if ('Notification' in window && Notification.permission === 'granted') {
        new Notification(title, { body })
      }
      return
    }
    await invoke('send_notification', { title, body })
  }

  async function updateTrayStatus(connected: boolean): Promise<void> {
    if (!isTauri()) return
    await invoke('update_tray_status', { connected })
  }

  async function sendTrayNotification(title: string, body: string): Promise<void> {
    if (!isTauri()) return
    await invoke('send_tray_notification', { title, body })
  }

  async function emitTrayStatus(
    realtimeConnected: boolean,
    offline: boolean,
    updateAvailable: boolean,
    updateVersion: string
  ): Promise<void> {
    if (!isTauri()) return
    await invoke('emit_tray_status', {
      realtimeConnected,
      offline,
      updateAvailable,
      updateVersion
    })
  }

  async function notifyTrade(symbol: string, action: string, price: number): Promise<void> {
    await sendNotification('成交提醒', `${symbol} ${action} @ ${price}`)
  }

  async function notifyAlarm(message: string): Promise<void> {
    await sendNotification('行情报警', message)
  }

  return { sendNotification, updateTrayStatus, sendTrayNotification, emitTrayStatus, notifyTrade, notifyAlarm }
}