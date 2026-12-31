import { fileURLToPath } from "node:url";
import { defineConfig } from "@playwright/test";

const liveURL = process.env.INKGRADE_LIVE_BASE_URL;
const baseURL = liveURL || "http://127.0.0.1:4173";

export default defineConfig({
  testDir: "./e2e",
  use: { baseURL },
  webServer: liveURL ? undefined : {
    command: "npm run preview -- --host 127.0.0.1 --port 4173 --strictPort",
    cwd: fileURLToPath(new URL("../frontend", import.meta.url)),
    url: baseURL,
  },
});
