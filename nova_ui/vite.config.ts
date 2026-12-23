import { defineConfig } from 'vite';
import solidPlugin from 'vite-plugin-solid';
import tailwindcss from '@tailwindcss/vite';

export default defineConfig({
  plugins: [solidPlugin(), tailwindcss()],
  server: {
    port: 5173,
    strictPort: true,
    proxy: {
      '/ws': {
        target: 'ws://127.0.0.1:8787',
        ws: true,
      },
      '/health': 'http://127.0.0.1:8787',
      '/token': 'http://127.0.0.1:8787',
      '/stats': 'http://127.0.0.1:8787',
      '/config': 'http://127.0.0.1:8787',
      '/analyze-screen': 'http://127.0.0.1:8787',
      '/voiceprint': 'http://127.0.0.1:8787',
      '/maps': 'http://127.0.0.1:8787',
      '/shopping': 'http://127.0.0.1:8787',
      '/api': 'http://127.0.0.1:8787',
    },
  },
  build: {
    target: 'es2022',
    outDir: 'dist',
    emptyOutDir: true,
    assetsInlineLimit: 4096,
    rollupOptions: {
      output: {
        manualChunks: {
          three: ['three'],
          livekit: ['livekit-client'],
        },
      },
    },
  },
});
