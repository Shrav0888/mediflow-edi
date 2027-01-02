import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      '/api': {
        target: 'https://mediflow-edi.onrender.com',
        changeOrigin: true,
      },
    },
  },
})
