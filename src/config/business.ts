let loadedConfig: { quantRootId?: number } | null = null

try {
  const raw = import.meta.env.VITE_BUSINESS_CONFIG
  if (raw) {
    loadedConfig = JSON.parse(raw) as { quantRootId?: number }
  }
} catch (e) {
  console.warn('[business] 业务配置解析失败，使用默认值:', e)
}

export const QUANT_ROOT_ID = loadedConfig?.quantRootId ?? 1100