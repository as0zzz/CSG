import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

const apiTarget = new URL(process.env.CSG_DEV_API_TARGET || 'http://127.0.0.1:8080');
const frontendOrigins = new Set(['http://127.0.0.1:5173', 'http://localhost:5173']);

export default defineConfig({
  plugins: [react()],
  server: {
    host: '127.0.0.1',
    port: 5173,
    strictPort: true,
    proxy: {
      '/api': {
        target: apiTarget.origin,
        changeOrigin: true,
        configure(proxy) {
          proxy.on('proxyReq', (outgoing, incoming) => {
            const origin = incoming.headers.origin;
            if (origin && frontendOrigins.has(origin)) outgoing.setHeader('origin', apiTarget.origin);
          });
        },
      }
    }
  }
});
