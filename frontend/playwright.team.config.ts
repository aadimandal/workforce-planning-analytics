import {defineConfig} from '@playwright/test';

export default defineConfig({
  testDir: './e2e',
  testMatch: 'competition-studio.spec.ts',
  timeout: 90_000,
  expect: {timeout: 15_000},
  workers: 1,
  use: {baseURL: 'http://127.0.0.1:18798', browserName: 'chromium', headless: true,
    actionTimeout: 15_000, trace: 'retain-on-failure', screenshot: 'only-on-failure'},
  webServer: {
    command: 'python -m uvicorn --app-dir tests registry_test_server:app --host 127.0.0.1 --port 18798',
    cwd: '..', url: 'http://127.0.0.1:18798/api/health', timeout: 60_000,
    env: {WPA_DECISION_STUDIO_ONLY: '1', WPA_CHAT_PROVIDER: 'disabled', WPA_GEMINI_ENABLED: '0',
      OMP_NUM_THREADS: '1', OPENBLAS_NUM_THREADS: '1'},
  },
});
