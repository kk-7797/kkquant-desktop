import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

// 后端默认 127.0.0.1:18788（quant_desk.api.app，与 scripts/serve.ps1、桌面 local.ts 同口径）；
// relay 与 REST 共用同一端口。历史值 8788 已废弃。
const API_TARGET = process.env.QD_API_TARGET || 'http://127.0.0.1:18788'

export default defineConfig({
  plugins: [vue()],
  server: {
    port: 5173,
    proxy: {
      '/api': {
        target: API_TARGET,
        changeOrigin: true,
        // guling-trader 的 relay 是 WebSocket，必须显式开启
        ws: true,
      },
    },
  },
})
