export interface HubTab {
  /** 页签标识，同时作为 URL 的 ?tab= 取值 */
  key: string
  label: string
  /** 页签内容组件（懒加载，切到哪个才加载哪个） */
  load: () => Promise<unknown>
}
