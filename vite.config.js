import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

export default defineConfig({
  plugins: [react()],
  server: {
    host: '0.0.0.0',
    port: 5173,
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:5000',
        changeOrigin: true,   // rewrite Host header so Flask sees its own origin
        secure: false,
        configure: (proxy) => {
          // Forward Set-Cookie from Flask back to the browser
          proxy.on('proxyRes', (proxyRes) => {
            const cookies = proxyRes.headers['set-cookie'];
            if (cookies) {
              // Remove Secure flag so cookies work over http in dev
              proxyRes.headers['set-cookie'] = cookies.map(c =>
                c.replace(/;\s*Secure/gi, '').replace(/SameSite=None/gi, 'SameSite=Lax')
              );
            }
          });
        }
      }
    }
  }
});
