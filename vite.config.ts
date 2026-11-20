import { defineConfig, loadEnv } from 'vite'
import vue from '@vitejs/plugin-vue'
import AutoImport from 'unplugin-auto-import/vite'
import Components from 'unplugin-vue-components/vite'
import { ElementPlusResolver } from 'unplugin-vue-components/resolvers'
import path from 'path'
import { readFileSync } from 'fs'

/**
 * SPA 导航放行：浏览器地址栏/刷新触发的文档请求（Accept 含 text/html）
 * 不代理到网关，改由 vite 返回 index.html 交给前端路由处理。
 * fetch/XHR 请求 Accept 为通配或 application/json，不受影响。
 */
function spaNavigateBypass(req) {
  const accept = req.headers.accept || ''
  if (accept.includes('text/html')) {
    return '/index.html'
  }
}

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), '')
  const gatewayTarget = env.VITE_PROXY_TARGET || 'http://localhost:9999'
  const pkgVersion = JSON.parse(readFileSync(path.resolve(__dirname, 'package.json'), 'utf-8')).version

  return {
    plugins: [
      vue(),
      AutoImport({
        resolvers: [ElementPlusResolver({ style: 'css' })],
        imports: [
          {
            vue: ['ref', 'computed', 'reactive', 'watch', 'watchEffect', 'onMounted', 'onUnmounted', 'nextTick', 'toRef', 'toRefs', 'unref', 'provide', 'inject', 'shallowRef', 'defineComponent', 'createApp', 'h'],
            'vue-router': ['useRouter', 'useRoute', 'onBeforeRouteLeave'],
            pinia: ['defineStore', 'storeToRefs']
          }
        ],
        dts: 'src/auto-imports.d.ts'
      }),
      Components({
        resolvers: [ElementPlusResolver({ style: 'css' })],
        dts: 'src/components.d.ts'
      })
    ],
    // 预构建 Element Plus 全部组件样式入口。
    // 不预置时，首次进入用到 table / input-number 等组件的页面会触发 vite
    // “new dependencies optimized → optimized dependencies changed → reloading”，
    // 表现为切页白屏、窗口短暂“未响应”。
    optimizeDeps: {
      include: [
        'element-plus',
        'element-plus/es/components/affix/style/css',
        'element-plus/es/components/alert/style/css',
        'element-plus/es/components/anchor/style/css',
        'element-plus/es/components/anchor-link/style/css',
        'element-plus/es/components/aside/style/css',
        'element-plus/es/components/autocomplete/style/css',
        'element-plus/es/components/avatar/style/css',
        'element-plus/es/components/avatar-group/style/css',
        'element-plus/es/components/backtop/style/css',
        'element-plus/es/components/badge/style/css',
        'element-plus/es/components/base/style/css',
        'element-plus/es/components/breadcrumb/style/css',
        'element-plus/es/components/breadcrumb-item/style/css',
        'element-plus/es/components/button/style/css',
        'element-plus/es/components/button-group/style/css',
        'element-plus/es/components/calendar/style/css',
        'element-plus/es/components/card/style/css',
        'element-plus/es/components/carousel/style/css',
        'element-plus/es/components/carousel-item/style/css',
        'element-plus/es/components/cascader/style/css',
        'element-plus/es/components/cascader-panel/style/css',
        'element-plus/es/components/check-tag/style/css',
        'element-plus/es/components/checkbox/style/css',
        'element-plus/es/components/checkbox-button/style/css',
        'element-plus/es/components/checkbox-group/style/css',
        'element-plus/es/components/col/style/css',
        'element-plus/es/components/collapse/style/css',
        'element-plus/es/components/collapse-item/style/css',
        'element-plus/es/components/collapse-transition/style/css',
        'element-plus/es/components/color-picker/style/css',
        'element-plus/es/components/color-picker-panel/style/css',
        'element-plus/es/components/config-provider/style/css',
        'element-plus/es/components/container/style/css',
        'element-plus/es/components/countdown/style/css',
        'element-plus/es/components/date-picker/style/css',
        'element-plus/es/components/date-picker-panel/style/css',
        'element-plus/es/components/descriptions/style/css',
        'element-plus/es/components/descriptions-item/style/css',
        'element-plus/es/components/dialog/style/css',
        'element-plus/es/components/divider/style/css',
        'element-plus/es/components/drawer/style/css',
        'element-plus/es/components/dropdown/style/css',
        'element-plus/es/components/dropdown-item/style/css',
        'element-plus/es/components/dropdown-menu/style/css',
        'element-plus/es/components/empty/style/css',
        'element-plus/es/components/footer/style/css',
        'element-plus/es/components/form/style/css',
        'element-plus/es/components/form-item/style/css',
        'element-plus/es/components/header/style/css',
        'element-plus/es/components/icon/style/css',
        'element-plus/es/components/image/style/css',
        'element-plus/es/components/image-viewer/style/css',
        'element-plus/es/components/infinite-scroll/style/css',
        'element-plus/es/components/input/style/css',
        'element-plus/es/components/input-number/style/css',
        'element-plus/es/components/input-otp/style/css',
        'element-plus/es/components/input-tag/style/css',
        'element-plus/es/components/link/style/css',
        'element-plus/es/components/loading/style/css',
        'element-plus/es/components/main/style/css',
        'element-plus/es/components/mention/style/css',
        'element-plus/es/components/menu/style/css',
        'element-plus/es/components/menu-item/style/css',
        'element-plus/es/components/menu-item-group/style/css',
        'element-plus/es/components/message/style/css',
        'element-plus/es/components/message-box/style/css',
        'element-plus/es/components/notification/style/css',
        'element-plus/es/components/option/style/css',
        'element-plus/es/components/option-group/style/css',
        'element-plus/es/components/overlay/style/css',
        'element-plus/es/components/page-header/style/css',
        'element-plus/es/components/pagination/style/css',
        'element-plus/es/components/popconfirm/style/css',
        'element-plus/es/components/popover/style/css',
        'element-plus/es/components/popper/style/css',
        'element-plus/es/components/progress/style/css',
        'element-plus/es/components/radio/style/css',
        'element-plus/es/components/radio-button/style/css',
        'element-plus/es/components/radio-group/style/css',
        'element-plus/es/components/rate/style/css',
        'element-plus/es/components/result/style/css',
        'element-plus/es/components/row/style/css',
        'element-plus/es/components/scrollbar/style/css',
        'element-plus/es/components/segmented/style/css',
        'element-plus/es/components/select/style/css',
        'element-plus/es/components/select-v2/style/css',
        'element-plus/es/components/skeleton/style/css',
        'element-plus/es/components/skeleton-item/style/css',
        'element-plus/es/components/slider/style/css',
        'element-plus/es/components/space/style/css',
        'element-plus/es/components/splitter/style/css',
        'element-plus/es/components/splitter-panel/style/css',
        'element-plus/es/components/statistic/style/css',
        'element-plus/es/components/step/style/css',
        'element-plus/es/components/steps/style/css',
        'element-plus/es/components/sub-menu/style/css',
        'element-plus/es/components/switch/style/css',
        'element-plus/es/components/tab-pane/style/css',
        'element-plus/es/components/table/style/css',
        'element-plus/es/components/table-column/style/css',
        'element-plus/es/components/table-v2/style/css',
        'element-plus/es/components/tabs/style/css',
        'element-plus/es/components/tag/style/css',
        'element-plus/es/components/text/style/css',
        'element-plus/es/components/time-picker/style/css',
        'element-plus/es/components/time-select/style/css',
        'element-plus/es/components/timeline/style/css',
        'element-plus/es/components/timeline-item/style/css',
        'element-plus/es/components/tooltip/style/css',
        'element-plus/es/components/tour/style/css',
        'element-plus/es/components/tour-step/style/css',
        'element-plus/es/components/transfer/style/css',
        'element-plus/es/components/tree/style/css',
        'element-plus/es/components/tree-select/style/css',
        'element-plus/es/components/tree-v2/style/css',
        'element-plus/es/components/upload/style/css',
        'element-plus/es/components/virtual-list/style/css',
        'element-plus/es/components/watermark/style/css'
      ]
    },
    server: {
      host: '0.0.0.0',
      port: parseInt(env.VITE_PORT || '5183'),
      strictPort: false,
      proxy: {
        // 与 SPA 路由共用前缀（/system/**、/quant/** 等）的代理，
        // 必须对文档导航请求（Accept: text/html）放行返回 index.html，
        // 否则刷新/深链接（如 /system/user、/quant/strategy）会被代理到网关返回 401 JSON。
        // 桌面端系统类接口 → 网关 /api/desktop/**（StripPrefix=2，注入 X-Client-Type=desktop）
        '/api/desktop/': {
          target: gatewayTarget,
          changeOrigin: true,
          secure: false
        },
        // AI 接口 → 网关 /ai/**
        '/ai/': {
          target: gatewayTarget,
          changeOrigin: true,
          secure: false,
          bypass: spaNavigateBypass
        },
        // 系统管理接口 → 网关 /system/**
        '/system/': {
          target: gatewayTarget,
          changeOrigin: true,
          secure: false,
          bypass: spaNavigateBypass
        },
        // 量化接口 → 网关 /quant/**（Controller 自带 /quant 前缀）
        '/quant/': {
          target: gatewayTarget,
          changeOrigin: true,
          secure: false,
          bypass: spaNavigateBypass
        },
        // WebSocket
        '/ws/': {
          target: gatewayTarget,
          changeOrigin: true,
          secure: false,
          ws: true,
          headers: { Connection: 'Upgrade', Upgrade: 'websocket' }
        },
        // relay Admin API
        '/admin/': {
          target: env.VITE_RELAY_ADMIN_URL || 'http://127.0.0.1:8001',
          changeOrigin: true,
          secure: false,
          rewrite: (p) => p.replace(/^\/admin/, ''),
          bypass: spaNavigateBypass
        }
      }
    },
    resolve: {
      alias: {
        '@': path.resolve(__dirname, './src'),
        // 本地 Agent 内核（仓库内源码包，无构建步骤）
        '@kk/agent-core': path.resolve(__dirname, './packages/agent-core/src/index.ts')
      }
    },
    css: {
      preprocessorOptions: {
        scss: { api: 'modern-compiler' }
      }
    },
    build: {
      target: 'es2020',
      minify: 'esbuild',
      chunkSizeWarningLimit: 500,
      rollupOptions: {
        output: {
          manualChunks(id) {
            if (id.includes('echarts') || id.includes('vue-echarts') || id.includes('zrender')) return 'vendor-echarts'
            if (id.includes('element-plus')) return 'vendor-element-plus'
            if (id.includes('@tauri-apps')) return 'vendor-tauri'
            if (id.includes('@tanstack')) return 'vendor-virtual'
            if (id.includes('node_modules/vue/') || id.includes('node_modules/vue-router/') || id.includes('node_modules/pinia/')) return 'vendor-vue'
            if (id.includes('node_modules/axios/')) return 'vendor-axios'
            return undefined
          }
        }
      }
    },
    clearScreen: false,
    define: {
      __APP_VERSION__: JSON.stringify(pkgVersion)
    }
  }
})