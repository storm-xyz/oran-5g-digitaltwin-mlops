import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';

// Dev-server only. This never reaches the browser bundle, so it must NOT be a
// VITE_* name (those are inlined into client code by Vite at build time).
// The browser talks to the API through same-origin relative paths instead —
// see VITE_API_URL in src/config.js, which stays empty in normal deployments.
const proxyTarget = process.env.API_PROXY_TARGET || 'http://localhost:8000';

export default defineConfig({
  plugins: [react()],
  server: {
    port: 3000,
    host: '0.0.0.0',
    proxy: {
      '/api': {
        target: proxyTarget,
        changeOrigin: true,
        // Don't rewrite — FastAPI now has /api/* routes directly
      },
      '/ws': {
        target: proxyTarget,
        changeOrigin: true,
        ws: true,
      },
      '/health': {
        target: proxyTarget,
        changeOrigin: true,
      },
      '/predict': {
        target: proxyTarget,
        changeOrigin: true,
      },
    },
  },
  build: {
    outDir: 'build',
    sourcemap: false,
    chunkSizeWarningLimit: 900,
    rollupOptions: {
      output: {
        // Split heavy vendors into their own chunks for better caching on
        // repeat visits (charts library only loads where it's needed).
        manualChunks: {
          react: ['react', 'react-dom'],
          charts: ['recharts'],
        },
      },
    },
  },
});
