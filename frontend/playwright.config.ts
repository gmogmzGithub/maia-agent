import { defineConfig, devices } from "@playwright/test";

const mobileDevices = { iphone: "iPhone 13", pixel: "Pixel 7" } as const;
const mobileDevice = process.env.MAIA_E2E_DEVICE;
if (mobileDevice && !Object.hasOwn(mobileDevices, mobileDevice)) {
  throw new Error("MAIA_E2E_DEVICE debe ser iphone o pixel");
}

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  workers: 1,
  timeout: 60_000,
  use: {
    ...(mobileDevice ? devices[mobileDevices[mobileDevice as keyof typeof mobileDevices]] : {}),
    baseURL: "http://127.0.0.1:13000",
    trace: "retain-on-failure",
  },
});
