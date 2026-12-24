import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import { demoServer } from './server.js'

// npm run demo: the web with made-up data. No backend, nothing is saved, never part of the build.
export default defineConfig({ plugins: [vue(), demoServer()] })
