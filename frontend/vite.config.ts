import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// The TradeMind API binds to 127.0.0.1:8090. In dev, Vite proxies /api there; in production the
// backend serves frontend/dist at "/", so the app only ever uses relative /api/... URLs.
const API_TARGET = 'http://127.0.0.1:8090';

export default defineConfig({
  plugins: [react()],
  base: '/',
  server: {
    proxy: { '/api': { target: API_TARGET } },
  },
  preview: {
    proxy: { '/api': { target: API_TARGET } },
  },
  build: {
    outDir: 'dist',
    emptyOutDir: true,
    sourcemap: false,
  },
});
