import type { ConfigContext, ExpoConfig } from "expo/config";

import appJson from "./app.json";
import {
  includeDevClientPlugin,
  releaseProfile,
  requireReleaseBuildSecrets,
  sentryPluginOptions,
  simulatorWithoutAppleSignIn,
  updatesUrl,
} from "./lib/easBuildConfig.js";

function iosUrlSchemeFromClientId(iosClientId: string): string | null {
  const trimmed = iosClientId.trim();
  if (!trimmed.endsWith(".apps.googleusercontent.com")) return null;
  return `com.googleusercontent.apps.${trimmed.replace(".apps.googleusercontent.com", "")}`;
}

/** ML Kit ships its simulator slice for Intel only, and an Apple-silicon iOS 26 simulator
 * runs no Intel app: a simulator build links it out, and the scanner says the live camera
 * needs a newer build (the camera is not in a simulator anyway). */
const SIMULATOR_OMITS = ["react-native-vision-camera-mlkit"];

function simulatorOmits(plugin: NonNullable<ExpoConfig["plugins"]>[number]): boolean {
  const name: unknown = Array.isArray(plugin) ? plugin[0] : plugin;
  return typeof name === "string" && SIMULATOR_OMITS.includes(name);
}

/**
 * The host a shared chat's link names (`https://{host}/s/{id}`, EXPO_PUBLIC_SHARE_HOST): with
 * it, the phone opens such a link in Recall when it is installed (iOS universal links, Android
 * app links, verified by the files the API serves from that host's `/.well-known/`). Without
 * it, or with anything but a host name, a link opens in the browser. A native change: a new
 * build (docs/PRODUCTION.md, Shared links).
 */
export function shareLinkHost(value: string | undefined): string | null {
  const host = (value ?? "").trim().toLowerCase();
  return /^[a-z0-9-]+(\.[a-z0-9-]+)+$/.test(host) ? host : null;
}

function shareLinkIntentFilter(host: string): NonNullable<NonNullable<ExpoConfig["android"]>["intentFilters"]>[number] {
  return {
    action: "VIEW",
    autoVerify: true,
    category: ["BROWSABLE", "DEFAULT"],
    data: [{ scheme: "https", host, pathPrefix: "/s/" }],
  };
}

export default ({ config }: ConfigContext): ExpoConfig => {
  const base = appJson.expo as ExpoConfig;
  const buildProfile = releaseProfile(process.env);
  requireReleaseBuildSecrets(
    buildProfile,
    process.env.EAS_BUILD_PLATFORM ?? "",
    process.env,
  );
  const includeDevClient = includeDevClientPlugin(buildProfile);
  const simulator = simulatorWithoutAppleSignIn(buildProfile, process.env);
  const appleSignIn = !simulator;
  const sentryPlugin: [string, ReturnType<typeof sentryPluginOptions>] | null =
    process.env.EXPO_PUBLIC_SENTRY_DSN?.trim()
      ? ["@sentry/react-native/expo", sentryPluginOptions(process.env)]
      : null;
  const plugins: ExpoConfig["plugins"] = [
    // Registered first so its entitlements mod runs last, after the Apple plugin's.
    ...(appleSignIn ? [] : (["./plugins/withoutAppleSignIn.js"] as const)),
    ...(includeDevClient ? (["expo-dev-client"] as const) : []),
    ...(sentryPlugin ? [sentryPlugin] : []),
    // A simulator build also leaves out ML Kit (react-native.config.js unlinks it).
    ...(base.plugins ?? []).filter((plugin) => !simulator || !simulatorOmits(plugin)),
    // PurchasesHybridCommon from RevenueCat's release tag when CocoaPods trunk lacks it.
    "./plugins/purchasesHybridCommonPod.js",
  ];
  const iosUrlScheme = iosUrlSchemeFromClientId(
    process.env.EXPO_PUBLIC_GOOGLE_IOS_CLIENT_ID ?? "",
  );
  const webClientId = process.env.EXPO_PUBLIC_GOOGLE_WEB_CLIENT_ID ?? "";

  if (webClientId && !/your-google/i.test(webClientId)) {
    const googlePluginConfig: { iosUrlScheme?: string } = {};
    if (iosUrlScheme) googlePluginConfig.iosUrlScheme = iosUrlScheme;
    plugins.push(["@react-native-google-signin/google-signin", googlePluginConfig]);
    if (iosUrlScheme) plugins.push("./plugins/googleSignInPodfile.js");
  }

  const iosInfoPlist: Record<string, unknown> = {
    ...(base.ios?.infoPlist ?? {}),
  };
  if (includeDevClient) {
    iosInfoPlist.NSAppTransportSecurity = { NSAllowsLocalNetworking: true };
  }

  const shareHost = shareLinkHost(process.env.EXPO_PUBLIC_SHARE_HOST);

  const projectId = process.env.EXPO_PUBLIC_EAS_PROJECT_ID;
  const updatesFrom = updatesUrl(projectId);

  return {
    ...config,
    ...base,
    plugins,
    // Over-the-air JS updates (EAS Update). Which builds may take an update is
    // decided by app.json's runtimeVersion, the native fingerprint: any native change
    // makes a new one, and needs a store build (docs/PRODUCTION.md, OTA updates).
    updates: updatesFrom ? { ...base.updates, url: updatesFrom } : base.updates,
    ios: {
      ...base.ios,
      usesAppleSignIn: appleSignIn,
      infoPlist: iosInfoPlist,
      ...(shareHost ? { associatedDomains: [`applinks:${shareHost}`] } : {}),
    },
    android: {
      ...base.android,
      intentFilters: [
        ...(base.android?.intentFilters ?? []),
        ...(shareHost ? [shareLinkIntentFilter(shareHost)] : []),
      ],
    },
    extra: {
      ...base.extra,
      appleSignIn,
      eas: {
        projectId,
      },
    },
  };
};
