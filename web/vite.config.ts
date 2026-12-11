import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// base './' keeps asset URLs relative, so a static build works from any
// sub-folder (e.g. turgibot.com/gr-playground/). In dev, /api goes to the
// Python server (server/, default port 8000).
export default defineConfig({
  base: './',
  plugins: [react()],
  server: {
    proxy: {
      '/api': 'http://127.0.0.1:8000',
    },
  },
})
