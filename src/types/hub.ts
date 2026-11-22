export interface HubTab {
  /** 页签标识，同时作为 URL 的 ?tab= 取值 */
  key: string
  label: string
  /** 页签内容组件（懒加载，切到哪个才加载哪个） */
  load: () => Promise<unknown>
  /**
   * 实盘模式下的页签名称（如「模拟盘」→「实盘」）。
   * 内容由页签组件自己按交易模式决定（见 TradingLedgerTab），不在 Hub 层换组件，
   * 避免 KeepAlive 切异步组件造成白屏；不填则该页签在两种模式下都用 label。
   */
  liveLabel?: string
}
