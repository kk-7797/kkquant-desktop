export function getBrowserLang(): string {
  const nav = navigator as Navigator & { userLanguage?: string }
  const browserLang = navigator.language || nav.userLanguage || 'zh-CN'
  const lang = browserLang.split('-')[0]
  return lang === 'zh' ? 'zh-CN' : 'en-US'
}

export function setBrowserLang(lang: string): void {
  try {
    localStorage.setItem('lang', lang)
  } catch {
    // ignore
  }
}

export function getStoredLang(): string | null {
  try {
    return localStorage.getItem('lang')
  } catch {
    return null
  }
}