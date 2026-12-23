/** EAS build profile helpers. CJS so Expo's isolated app.config compile can require it. */

/* global __dirname -- CommonJS, required by app.config.ts at build time */
const fs = require("fs");
const path = require("path");

const LOOPBACK_HOSTS = new Set(["localhost", "127.0.0.1", "::1"]);

function includeDevClientPlugin(buildProfile) {
  return !buildProfile || buildProfile === "development";
}

/** EAS Build sets EAS_BUILD_PROFILE; an over-the-air update sets RECALL_UPDATE_PROFILE
 * so its bundle is checked like a release build of the same profile. */
function releaseProfile(env) {
  return env.EAS_BUILD_PROFILE?.trim() || env.RECALL_UPDATE_PROFILE?.trim() || "";
}

/** EAS Update's address for the project. Without a project ID, updates stay off. */
function updatesUrl(projectId) {
  const id = projectId?.trim();
  return id ? `https://u.expo.dev/${id}` : null;
}

function assertReleaseApiUrl(apiUrl, envName) {
  const trimmed = apiUrl?.trim();
  if (!trimmed) {
    throw new Error(`${envName} must be set to a public https:// URL`);
  }
  let parsed;
  try {
    parsed = new URL(trimmed);
  } catch {
    throw new Error(`${envName} must be a valid https:// URL, got "${trimmed}"`);
  }
  const host = parsed.hostname.toLowerCase();
  if (parsed.protocol !== "https:" || LOOPBACK_HOSTS.has(host)) {
    throw new Error(
      `${envName} must be a public https:// URL for release builds, got "${trimmed}"`,
    );
  }
}

function requirePublicApiUrlForReleaseBuild(buildProfile, apiUrl) {
  if (buildProfile !== "production" && buildProfile !== "preview") return;
  try {
    assertReleaseApiUrl(apiUrl, "EXPO_PUBLIC_API_URL");
  } catch (error) {
    const message = error instanceof Error ? error.message : String(error);
    throw new Error(
      `${message}. Set EXPO_PUBLIC_API_URL in EAS secrets for production and preview builds`,
    );
  }
}

/** `pnpm ios:sim` sets RECALL_IOS_SIMULATOR=1: a local simulator build without Sign in
 * with Apple, whose entitlement makes Expo demand a signing certificate even for a
 * simulator, and without ML Kit (an Intel-only simulator slice). A release build never
 * drops either. */
function simulatorWithoutAppleSignIn(buildProfile, env) {
  if (env.RECALL_IOS_SIMULATOR?.trim() !== "1") return false;
  if (buildProfile === "production" || buildProfile === "preview") {
    throw new Error(
      `RECALL_IOS_SIMULATOR is for local simulator builds, not a ${buildProfile} build`,
    );
  }
  return true;
}

/** With a DSN, a release build uploads source maps and debug symbols to Sentry, and
 * Sentry's Xcode and Gradle steps fail the build at its very end when that upload fails.
 * Checked on the EAS worker only (EAS_BUILD): the CLI resolves this config on a laptop or
 * in CI without Secret-visibility variables, where SENTRY_AUTH_TOKEN belongs.
 * SENTRY_DISABLE_AUTO_UPLOAD=true, Sentry's own switch, ships without the upload. */
function missingSentryUploadSecrets(env) {
  if (!env.EXPO_PUBLIC_SENTRY_DSN?.trim() || !env.EAS_BUILD?.trim()) return [];
  if (env.SENTRY_DISABLE_AUTO_UPLOAD?.trim() === "true") return [];
  return ["SENTRY_ORG", "SENTRY_PROJECT", "SENTRY_AUTH_TOKEN"].filter(
    (key) => !env[key]?.trim(),
  );
}

/** Options for `@sentry/react-native/expo`: the org and project its upload step names. */
function sentryPluginOptions(env) {
  const options = {};
  const organization = env.SENTRY_ORG?.trim();
  const project = env.SENTRY_PROJECT?.trim();
  if (organization) options.organization = organization;
  if (project) options.project = project;
  return options;
}

/** The prefix of each store's RevenueCat SDK key. A production build or update holding any
 * other key (the Test Store's `test_` keys in the local `.env`) would sell nothing in the
 * stores; a preview build may use the Test Store. */
const STORE_REVENUECAT_KEY_PREFIX = {
  EXPO_PUBLIC_REVENUECAT_IOS_API_KEY: "appl_",
  EXPO_PUBLIC_REVENUECAT_ANDROID_API_KEY: "goog_",
};

function nonStoreRevenueCatKeys(buildProfile, buildPlatform, env) {
  if (buildProfile !== "production") return [];
  const names = [];
  if (buildPlatform !== "android") names.push("EXPO_PUBLIC_REVENUECAT_IOS_API_KEY");
  if (buildPlatform !== "ios") names.push("EXPO_PUBLIC_REVENUECAT_ANDROID_API_KEY");
  return names.filter((name) => {
    const key = env[name]?.trim();
    return key && !key.startsWith(STORE_REVENUECAT_KEY_PREFIX[name]);
  });
}

/** Where Android's Firebase config for push lives, relative to apps/mobile. Committed: it is
 * no secret (it ships inside the APK), and a committed file is the one copy `eas build`,
 * `eas update` and the update workflow's fingerprint check all read, so their native
 * fingerprints agree. */
const GOOGLE_SERVICES_FILE = "./google-services.json";

/** Whether the Firebase config (GOOGLE_SERVICES_FILE) is beside app.json (this file is in lib/). */
function googleServicesFileCommitted() {
  return fs.existsSync(path.join(__dirname, "..", GOOGLE_SERVICES_FILE));
}

/** Android push needs Firebase: without its config (GOOGLE_SERVICES_FILE) the Expo push token cannot
 * be fetched and no reminder or push reaches an Android phone. Checked on the EAS worker
 * only, as the Sentry upload is, so a laptop or CI resolving the config is never stopped. */
function missingAndroidPushConfig(buildPlatform, env, hasGoogleServicesFile) {
  if (buildPlatform === "ios" || !env.EAS_BUILD?.trim()) return [];
  return hasGoogleServicesFile ? [] : ["google-services.json"];
}

/** `hasGoogleServicesFile`: whether the Firebase config exists beside app.json (app.config.ts
 * looks; tests pass it). */
function requireReleaseBuildSecrets(buildProfile, buildPlatform, env, hasGoogleServicesFile = false) {
  if (buildProfile !== "production" && buildProfile !== "preview") return;

  requirePublicApiUrlForReleaseBuild(buildProfile, env.EXPO_PUBLIC_API_URL);
  const required = [
    ["EXPO_PUBLIC_EAS_PROJECT_ID", env.EXPO_PUBLIC_EAS_PROJECT_ID],
    ["EXPO_PUBLIC_GOOGLE_WEB_CLIENT_ID", env.EXPO_PUBLIC_GOOGLE_WEB_CLIENT_ID],
  ];
  if (buildPlatform !== "android") {
    required.push(
      ["EXPO_PUBLIC_GOOGLE_IOS_CLIENT_ID", env.EXPO_PUBLIC_GOOGLE_IOS_CLIENT_ID],
      ["EXPO_PUBLIC_REVENUECAT_IOS_API_KEY", env.EXPO_PUBLIC_REVENUECAT_IOS_API_KEY],
    );
  }
  if (buildPlatform !== "ios") {
    required.push([
      "EXPO_PUBLIC_REVENUECAT_ANDROID_API_KEY",
      env.EXPO_PUBLIC_REVENUECAT_ANDROID_API_KEY,
    ]);
  }
  // Without it a crash on a user's phone reaches no one. An update without it would turn
  // crash reports off on every phone that takes it. A preview build may go without.
  if (buildProfile === "production") {
    required.push(["EXPO_PUBLIC_SENTRY_DSN", env.EXPO_PUBLIC_SENTRY_DSN]);
  }

  const missing = required.filter(([, value]) => !value?.trim()).map(([key]) => key);
  missing.push(...missingAndroidPushConfig(buildPlatform, env, hasGoogleServicesFile));
  const missingSentry = missingSentryUploadSecrets(env);
  if (missing.length > 0 || missingSentry.length > 0) {
    const pushHint = missing.includes("google-services.json")
      ? ". Android push needs google-services.json: download it from the Firebase console" +
        " (the Android app com.raylem.app) and commit it beside app.json as google-services.json"
      : "";
    const sentryHint =
      missingSentry.length > 0
        ? ". EXPO_PUBLIC_SENTRY_DSN is set, so the build uploads source maps to Sentry;" +
          " set the Sentry values or SENTRY_DISABLE_AUTO_UPLOAD=true"
        : "";
    throw new Error(
      `Missing EAS secrets for ${buildProfile} ${buildPlatform || "release"} build: ${[...missing, ...missingSentry].join(", ")}${pushHint}${sentryHint}`,
    );
  }
  const testKeys = nonStoreRevenueCatKeys(buildProfile, buildPlatform, env);
  if (testKeys.length > 0) {
    throw new Error(
      `${testKeys.join(", ")} must be the store's RevenueCat SDK key (appl_ for iOS, goog_ for Android) in a production build, not a Test Store key`,
    );
  }
}

module.exports = {
  GOOGLE_SERVICES_FILE,
  googleServicesFileCommitted,
  includeDevClientPlugin,
  releaseProfile,
  updatesUrl,
  requirePublicApiUrlForReleaseBuild,
  requireReleaseBuildSecrets,
  sentryPluginOptions,
  simulatorWithoutAppleSignIn,
};
