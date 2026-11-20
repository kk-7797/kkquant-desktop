/* eslint-disable @typescript-eslint/no-explicit-any */

import { createI18n } from 'vue-i18n'
import zhCN from './lang/zh-CN'
import enUS from './lang/en-US'
import { getBrowserLang } from '@/utils/lang'

const messages = {
  'zh-CN': zhCN,
  'en-US': enUS
}

const savedLang = localStorage.getItem('language')
const browserLang = getBrowserLang()
const defaultLang = savedLang || browserLang || 'zh-CN'

export const i18n = createI18n({
  legacy: false,
  locale: defaultLang,
  fallbackLocale: 'en-US',
  messages,
  silentTranslationWarn: true
})

export const setupI18n = (app: any) => {
  app.use(i18n)
}

export { useI18n } from 'vue-i18n'