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
      // 口径从“三类纯逻辑目录”扩到真实交付面：接口封装、页面、agent-core 包。
      // 之前 86% 只描述 composables/stores/utils，api 与 views 完全不进统计。
      include: [
        'src/api/**',
        'src/views/**',
        'src/composables/**',
        'src/stores/**',
        'src/utils/**',
        'packages/agent-core/src/**'
      ],
      exclude: ['**/*.spec.ts', '**/*.d.ts', 'src/views/**/__tests__/**', 'src/api/**/__tests__/**'],
      // 门槛按扩口径后的实测值（2026-12-07 补测后：语句/行 41.27%、分支 76.35%、函数 54.60%）
      // 下调 1–2 点定基线，目的是“只准升不准降”，而不是把现状当目标。
      thresholds: {
        statements: 40,
        branches: 75,
        functions: 53,
        lines: 40
      }
    }
  }
})