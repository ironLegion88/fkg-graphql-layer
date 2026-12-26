import { defineConfig, devices } from '@playwright/test';

const hasRealBackendFlag = process.argv.some(
  (arg, i, arr) =>
    arg === '--project=real-backend' ||
    (arg === '--project' && arr[i + 1] === 'real-backend'),
);
const hasChromiumFlag = process.argv.some(
  (arg, i, arr) =>
    arg === '--project=chromium' ||
    (arg === '--project' && arr[i + 1] === 'chromium'),
);
const isRealOnly = hasRealBackendFlag && !hasChromiumFlag;

export default defineConfig({
  testDir: './e2e',
  timeout: 30000,
  expect: {
    timeout: 5000,
  },
  fullyParallel: false,
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 1 : 0,
  workers: 1,
  reporter: process.env.CI
    ? [['list'], ['github'], ['json', { outputFile: 'playwright-report/report.json' }]]
    : 'list',
  use: {
    baseURL: 'http://localhost:5173',
    trace: process.env.CI ? 'retain-on-failure' : 'on-first-retry',
    screenshot: 'only-on-failure',
  },
  projects: [
    {
      name: 'chromium',
      testIgnore: ['**/real-backend/**'],
      use: { ...devices['Desktop Chrome'] },
    },
    {
      name: 'real-backend',
      testMatch: ['**/real-backend/**/*.spec.ts'],
      timeout: 60000,
      use: { ...devices['Desktop Chrome'] },
    },
  ],
  ...(isRealOnly
    ? {}
    : {
        webServer: {
          command: 'npm run dev',
          url: 'http://localhost:5173',
          reuseExistingServer: true,
          timeout: 120000,
        },
      }),
});
