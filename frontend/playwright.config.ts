import { defineConfig } from "@playwright/test";

// Drives the built console (frontend/dist, served by the API) as a person would. The API runs with fake tools and
// in-memory stores; replies come from the model in ../.env, so a key is needed, as for every keelchat test.
// `npm run build` first, then `npm run e2e`.
const PORT = 8050;

export default defineConfig({
  testDir: "./e2e",
  timeout: 150_000,
  expect: { timeout: 60_000 },
  retries: 1,
  workers: 1,
  reporter: [["list"]],
  use: { baseURL: `http://127.0.0.1:${PORT}`, viewport: { width: 1280, height: 800 }, trace: "retain-on-failure" },
  webServer: {
    command: `cd .. && DATABASE_URL= REDIS_URL= KEELCHAT_API_KEY= KEELCHAT_TOOLS=fake KEELCHAT_DATA_ROOT=$PWD/examples/data exec .venv/bin/python -m uvicorn keelchat.api.app:create_app --factory --port ${PORT}`,
    url: `http://127.0.0.1:${PORT}/health`,
    timeout: 120_000,
    reuseExistingServer: false,
  },
});
