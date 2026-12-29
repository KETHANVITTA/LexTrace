import { defineConfig, devices } from "@playwright/test";

// Starts the real backend (fake LLM, throwaway SQLite database) and the Vite dev server.
// The first account registered on a fresh database becomes admin; global-setup.ts does that.
export default defineConfig({
  testDir: "./tests",
  globalSetup: "./global-setup.ts",
  fullyParallel: false,
  workers: 1,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? [["github"], ["html", { open: "never" }]] : "list",
  timeout: 45_000,
  use: { baseURL: "http://localhost:5173", trace: "retain-on-failure", screenshot: "only-on-failure" },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: [
    {
      command:
        "sh -c 'rm -f e2e.db e2e.db-wal e2e.db-shm && rm -rf e2e-storage && " +
        "LLM_BACKEND=fake DATABASE_URL=sqlite:///./e2e.db STORAGE_DIR=./e2e-storage " +
        "AUTH_RATE_LIMIT_PER_HOUR=10000 RATE_LIMIT_PER_HOUR=10000 python -m uvicorn app.main:app --port 8000'",
      cwd: "../backend",
      url: "http://localhost:8000/api/health",
      reuseExistingServer: !process.env.CI,
      timeout: 60_000,
    },
    {
      command: "npm run dev -- --port 5173",
      cwd: "../frontend",
      url: "http://localhost:5173",
      reuseExistingServer: !process.env.CI,
      timeout: 60_000,
    },
  ],
});
