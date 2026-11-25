import { defineConfig } from '@playwright/test';

export default defineConfig({
  testDir: './e2e',
  testMatch: 'study-mode.spec.ts',
  outputDir: './playwright-report/study-artifacts',
  timeout: 90_000,
  expect: {timeout: 15_000},
  workers: 1,
  use: {baseURL: 'http://127.0.0.1:18191',browserName:'chromium',headless:true,actionTimeout:15_000,trace:'retain-on-failure'},
  webServer: {
    command:'python -m uvicorn --app-dir tests registry_test_server:app --host 127.0.0.1 --port 18191',
    cwd:'..',
    url:'http://127.0.0.1:18191/api/research/study',
    timeout:60_000,
    env:{OMP_NUM_THREADS:'1',OPENBLAS_NUM_THREADS:'1',WPA_STUDY_MODE:'rehearsal',WPA_CHAT_PROVIDER:'disabled',WPA_GEMINI_ENABLED:'0'},
  },
});
