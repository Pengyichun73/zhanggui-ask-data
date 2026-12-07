import { defineConfig, loadEnv } from 'vite'
import vue from '@vitejs/plugin-vue'

export default defineConfig(({ mode }) => {
  const environment = loadEnv(mode, '.', ['VITE_', 'VERCEL_'])
  if (environment.VERCEL_ENV === 'production' && !environment.VITE_TURNSTILE_SITE_KEY?.trim()) {
    throw new Error('Vercel production build requires VITE_TURNSTILE_SITE_KEY.')
  }
  return {
    plugins: [vue()],
    server: {
      host: '127.0.0.1',
      port: 5190,
      strictPort: true,
      proxy: {
        '/api': { target: 'http://127.0.0.1:8000', changeOrigin: true },
        '/healthz': { target: 'http://127.0.0.1:8000', changeOrigin: true },
      },
    },
    preview: { host: '127.0.0.1', port: 5190, strictPort: true },
  }
})
