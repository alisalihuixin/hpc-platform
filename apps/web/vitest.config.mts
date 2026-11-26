import { defineConfig } from 'vitest/config';

export default defineConfig({
  test: {
    // Only the pure helpers live here; browser behaviour is covered by Playwright.
    include: ['src/**/*.test.ts'],
    environment: 'node',
  },
});
