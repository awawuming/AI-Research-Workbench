import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      // 后端 FastAPI（backend/.env 的 ARW_PORT）
      '/api': {
        target: 'http://127.0.0.1:8601',
        changeOrigin: true,
      },
    },
  },
})
