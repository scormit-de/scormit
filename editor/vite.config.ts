// Editor-Build (ADR 0001): Ausgabe nach app/static/editor/, die Jinja-Seite
// bindet die Dateien über .vite/manifest.json ein (app/services/editor_assets.py).
import { defineConfig } from 'vitest/config';
import react from '@vitejs/plugin-react';

export default defineConfig({
  plugins: [react()],
  base: '/static/editor/',
  build: {
    outDir: '../app/static/editor',
    emptyOutDir: true,
    manifest: true,
    sourcemap: false,
    rollupOptions: { input: 'src/main.tsx' },
  },
  test: {
    environment: 'jsdom',
    include: ['src/**/*.test.ts', 'src/**/*.test.tsx'],
  },
});
