import { defineConfig } from 'vitest/config'
import vue from '@vitejs/plugin-vue'
import path from 'path'

export default defineConfig({
  plugins: [vue()],
  resolve: {
    alias: {
      '@': path.resolve(__dirname, './src'),
      '@kk/agent-core': path.resolve(__dirname, './packages/agent-core/src/index.ts')
    }
  },
  test: {
    environment: 'jsdom',
    // 纯逻辑用例（api 封装 / utils 纯函数）不需要 DOM：切 node 后省掉每个测试文件
    // 约 1–3s 的 jsdom 启动开销（全量回归的主要耗时来源）。
    // 组件、store、页面、composables 仍走 jsdom 兜底。
    environmentMatchGlobs: [
      ['src/api/**/*.spec.ts', 'node'],
      ['src/utils/**/*.spec.ts', 'node']
    ],
    globals: true,
    coverage: {
      provider: 'v8',
      reporter: ['text', 'json-summary'],
      include: ['src/composables/**', 'src/stores/**', 'src/utils/**']
    }
  }
})