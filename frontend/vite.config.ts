import { defineConfig, loadEnv } from 'vite'
import vue from '@vitejs/plugin-vue'

// API_TARGET=https://... runs the local web against another backend.
const target = loadEnv('', '.', 'API_').API_TARGET || 'http://127.0.0.1:8000'

export default defineConfig({
  plugins: [vue()],
  server: {
    proxy: {
      '/api': { target, changeOrigin: true },
      '/ws': { target, changeOrigin: true, ws: true },
    },
  },
})
