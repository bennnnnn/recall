import Constants from "expo-constants";

import { isExpoGo } from "@/lib/expoRuntime";

/**
 * Which app this is, for About, support reports and the API (which refuses a version below
 * its MIN_APP_VERSION, apps/api/app/core/app_version_gate.py): the binary's own version and
 * build (CFBundleShortVersionString and CFBundleVersion, or versionName and versionCode;
 * no build in Expo Go) and the over-the-air update it runs (none when it runs the update
 * built into the binary).
 */
type AppVersion = { version: string; build: string | null; update: string | null };

type UpdatesModule = {
  updateId: string | null;
  isEmbeddedLaunch: boolean;
  channel: string | null;
};

// Already in every binary (expo-notifications depends on it): the guard below is for jest.
type ApplicationModule = {
  nativeApplicationVersion: string | null;
  nativeBuildVersion: string | null;
};

/** A package with native code, once this binary has its native module (`nativeName`): an
 * older dev client may not, and plain tests have none. */
function optionalNative<T>(nativeName: string, load: () => T): T | null {
  try {
    const { requireOptionalNativeModule } =
      // eslint-disable-next-line @typescript-eslint/no-require-imports -- lazy: plain tests and old dev clients
      require("expo-modules-core") as typeof import("expo-modules-core");
    return requireOptionalNativeModule(nativeName) ? load() : null;
  } catch {
    return null;
  }
}

function loadApplication(): ApplicationModule | null {
  // eslint-disable-next-line @typescript-eslint/no-require-imports -- only once its native module is in this build
  return optionalNative("ExpoApplication", () => require("expo-application") as ApplicationModule);
}

function loadUpdates(): UpdatesModule | null {
  // eslint-disable-next-line @typescript-eslint/no-require-imports -- only once its native module is in this build
  return optionalNative("ExpoUpdates", () => require("expo-updates") as UpdatesModule);
}

export function appVersion(): AppVersion {
  // The binary's own, read from it: `expoConfig` is the config an over-the-air update was
  // published from, which may name another release than the one installed. Expo Go's own
  // are Expo Go's, so there the project's config names the version.
  const binary = isExpoGo() ? null : loadApplication();
  const ios = Constants.platform?.ios?.buildNumber ?? null;
  const androidCode = (Constants.platform?.android as { versionCode?: number | null } | undefined)?.versionCode;
  const updates = loadUpdates();
  const updateId = updates && !updates.isEmbeddedLaunch ? updates.updateId : null;
  return {
    version: binary?.nativeApplicationVersion || Constants.expoConfig?.version || "1.0.0",
    build:
      binary?.nativeBuildVersion || ios || (androidCode != null ? String(androidCode) : null),
    // The first block of the id is enough to find the update on EAS.
    update: updateId ? updateId.split("-")[0] : null,
  };
}

/**
 * The update channel this build listens on (eas.json names it after the build profile:
 * `production`, `preview`, `development`); none in Expo Go or a build without updates.
 */
export function updateChannel(): string | null {
  return loadUpdates()?.channel || null;
}

/** "1.0.0 (42)": the version with its native build, when there is one. */
export function versionLabel({ version, build }: AppVersion): string {
  return build ? `${version} (${build})` : version;
}

/**
 * What support needs to tell this app from another, as one line per field: the version and,
 * when it runs one, the over-the-air update (About copies it, Help's reports carry it).
 */
export function supportVersionText(app: AppVersion, t: (key: string) => string): string {
  return [
    `${t("settings.about_version")}: ${versionLabel(app)}`,
    ...(app.update ? [`${t("settings.about_update")}: ${app.update}`] : []),
  ].join("\n");
}
