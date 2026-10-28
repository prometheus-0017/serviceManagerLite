import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

// https://vite.dev/config/
export default defineConfig({
  plugins: [vue()],
  server: {
    port: 10173,
    proxy: {
      '/api': {
        target: 'http://localhost:11021',
        changeOrigin: true,
      },
    },
  },
})
