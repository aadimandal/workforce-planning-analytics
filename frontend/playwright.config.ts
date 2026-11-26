import { defineConfig } from '@playwright/test';

export default defineConfig({
  testDir: './e2e',
  // FastAPI serves the production browser policy in the dedicated security configuration.
  testIgnore: ['security.spec.ts','pilot-studio.spec.ts'],
  timeout: 90_000,
  expect: { timeout: 15_000 },
  workers: 1,
  use: { baseURL: 'http://127.0.0.1:15173', browserName: 'chromium', headless: true, actionTimeout: 15_000,
    trace: 'retain-on-failure', screenshot: 'only-on-failure' },
  webServer: [
    { command: 'python -m uvicorn --app-dir tests registry_test_server:app --host 127.0.0.1 --port 18000', cwd: '..',
      url: 'http://127.0.0.1:18000/api/health', timeout: 60_000,
      env: { OMP_NUM_THREADS: '1', OPENBLAS_NUM_THREADS: '1' } },
    { command: 'npm run dev -- --config vite.e2e.config.ts', url: 'http://127.0.0.1:15173' }
  ]
});
