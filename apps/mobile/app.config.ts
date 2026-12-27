/** What the phones' own projects are made from. They are generated, so they are not in Git. */
import { existsSync } from "node:fs";
import type { ExpoConfig } from "expo/config";

const server = process.env.STRATUM_URL ?? "http://localhost:55173";
const local = server.startsWith("http://");
// Sessions would travel in the open
if (local && !["localhost", "127.0.0.1"].includes(new URL(server).hostname))
  throw new Error("STRATUM_URL needs https, except on this computer");
// From Firebase. Without it the Android app works, but gets no pushes
const firebase = "./google-services.json";

const config: ExpoConfig = {
  name: "Stratum",
  slug: "stratum",
  version: "1.0.0",
  // Changing it also changes where the web's /phone page leads, and what pushes are sent to
  scheme: "stratum",
  orientation: "default",
  userInterfaceStyle: "automatic",
  icon: "./assets/icon.png",
  ios: {
    bundleIdentifier: "app.stratum.mobile",
    supportsTablet: true,
    infoPlist: { ITSAppUsesNonExemptEncryption: false },
  },
  android: {
    package: "app.stratum.mobile",
    adaptiveIcon: { foregroundImage: "./assets/adaptive.png", backgroundColor: "#00579a" },
    // Tokens and names of customers do not belong in a backup elsewhere
    allowBackup: false,
    // Added by the tools, and used by nothing here
    blockedPermissions: [
      "android.permission.SYSTEM_ALERT_WINDOW",
      "android.permission.READ_EXTERNAL_STORAGE",
      "android.permission.WRITE_EXTERNAL_STORAGE",
    ],
    ...(existsSync(firebase) ? { googleServicesFile: firebase } : {}),
  },
  plugins: [
    "expo-router",
    ["expo-secure-store", { configureAndroidBackup: false }],
    ["expo-notifications", { color: "#00579a", defaultChannel: "notices" }],
    [
      "expo-splash-screen",
      {
        image: "./assets/splash.png",
        imageWidth: 96,
        backgroundColor: "#eff5f5",
        dark: { image: "./assets/splash.png", backgroundColor: "#0f1619" },
      },
    ],
    // Plain http only while the server is this computer
    ["expo-build-properties", { android: { usesCleartextTraffic: local } }],
  ],
  extra: { server },
};
export default config;
