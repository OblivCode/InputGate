import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// https://vite.dev/config/
export default defineConfig({
  // Keep built assets relative for the desktop window.
  base: './',
  plugins: [react()],
  build: {
    // Include generated frontend assets inside the Python package.
    outDir: '../inputgate/web',
    emptyOutDir: true,
  },
})
