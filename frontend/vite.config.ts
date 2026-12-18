import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// design/tokens.css 在 frontend/ 外面，需放行
export default defineConfig({ plugins: [react()], server: { host: '127.0.0.1', fs: { allow: ['..'] } } })
