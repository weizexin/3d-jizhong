import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import { campusMapData } from './scripts/campus-map-data.mjs';

const submissionProxy = process.env.CAMPUS_SUBMISSION_ORIGIN;
const proxy = submissionProxy ? { '/api': submissionProxy } : undefined;

export default defineConfig({
  base: './',
  plugins: [react(), campusMapData()],
  server: {
    // 监听所有网卡，方便手机连同一 Wi-Fi 通过局域网 IP 真机访问
    host: true,
    port: 5173,
    proxy,
    strictPort: false,
  },
  preview: {
    host: '127.0.0.1',
    port: 4173,
    proxy,
    strictPort: false,
  },
  build: {
    target: 'es2020',
    chunkSizeWarningLimit: 4096,
    assetsInlineLimit: 0,
  },
});
