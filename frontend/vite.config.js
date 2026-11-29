import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import path from 'node:path'

const sharedDir = path.resolve(__dirname, '../shared')

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: {
      // The draft sequence is defined once, outside the frontend, and imported
      // by both ends. See shared/draft_spec.json.
      '@shared': sharedDir,
    },
  },
  server: {
    fs: {
      // Allow reading shared/, which lives above the Vite root.
      allow: ['..'],
    },
  },
})
