import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    // Host MUST be explicit. Vite's default is "localhost", which on this
    // Windows box resolves to the IPv6 loopback first. Measured 2026-11-08:
    //   curl http://127.0.0.1:5174/ -> HTTP 000 (connection refused)
    //   curl http://[::1]:5174/     -> HTTP 200
    //   curl http://localhost:5174/ -> HTTP 200
    // The launcher registry, Hub health probes and UI links all address
    // 127.0.0.1, so an IPv6-only bind read as "frontend never started".
    host: '127.0.0.1',
    port: Number(process.env.PORT) || 5174,
    proxy: {
      // 后端 FastAPI（backend/.env 的 ARW_PORT）
      '/api': {
        target: 'http://127.0.0.1:8601',
        changeOrigin: true,
      },
    },
  },
})
