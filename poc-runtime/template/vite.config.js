import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
// base './' so the build works under any /preview/<project>/<version>/ path
export default defineConfig({ base: './', plugins: [react()], build: { outDir: 'dist', emptyOutDir: true } })
