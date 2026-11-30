import { defineConfig } from 'vitest/config';

// Vendored from upstream commit e10afe49 (site project removed: apps/site is not vendored).
export default defineConfig({
  resolve: { conditions: ['open-bot-avatar/source'] },
  ssr: { resolve: { conditions: ['open-bot-avatar/source'] } },
  test: {
    projects: [
      { extends: true, test: { name: 'core', include: ['packages/core/tests/**/*.test.ts'], environment: 'node' } },
    ],
    pool: 'threads',
    maxWorkers: 2,
  },
});
