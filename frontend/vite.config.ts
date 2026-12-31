import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import tailwindcss from '@tailwindcss/vite'

const devApiTarget = (globalThis as typeof globalThis & {
  process?: { env?: Record<string, string | undefined> }
}).process?.env?.ZHANGGUI_DEV_API_TARGET ?? 'http://127.0.0.1:8000'

export default defineConfig({
  plugins: [vue(), tailwindcss()],
  build: {
    rollupOptions: {
      output: {
        onlyExplicitManualChunks: true,
        manualChunks(id) {
          if (/\/node_modules\/(echarts|zrender)\//.test(id)) return 'echarts'
          if (/\/node_modules\/(motion-v|motion-dom|motion-utils|framer-motion)\//.test(id)) return 'motion-v'
          return id.match(/\/src\/views\/(CatalogView|ChatView|McpView)\.vue(?:\?|$)/)?.[1]
        },
      },
    },
  },
  server: {
    host: '127.0.0.1',
    port: 5190,
    strictPort: true,
    proxy: {
      '/media': { target: devApiTarget, changeOrigin: true },
      '/api': { target: devApiTarget, changeOrigin: true },
      '/healthz': { target: devApiTarget, changeOrigin: true },
    },
  },
  preview: { host: '127.0.0.1', port: 5190, strictPort: true },
})
