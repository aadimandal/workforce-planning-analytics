import { defineConfig } from 'vite';

export default defineConfig({
  define: { 'import.meta.env.VITE_API_BASE': JSON.stringify('') },
  server: { host: '127.0.0.1', port: 15173, strictPort: true,
    proxy: { '/api': 'http://127.0.0.1:18000' } }
});
