import { defineConfig } from 'vitest/config'

export default defineConfig({
  test: {
    // 纯逻辑 + axios，不需要 DOM；网关/存储里对 localStorage 的访问都在 try 内。
    environment: 'node',
    globals: true,
  },
})
