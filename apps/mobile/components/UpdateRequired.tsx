import { useEffect, useSyncExternalStore } from "react";
import { Linking, Platform, StyleSheet, View } from "react-native";
import { StatusBar } from "expo-status-bar";
import { useTranslation } from "react-i18next";

import {
  type StoreLinks,
  subscribeUpdateRequired,
  updateRequiredLinks,
} from "@/lib/api/updateRequired";
import { markLaunchReady } from "@/lib/launchSplash";
import { reportFailure } from "@/lib/sentry";
import { useTheme } from "@/lib/theme/colors";
import { StateView } from "@/ui/feedback/StateView";

/** The store links once the API stopped serving this build (lib/api/updateRequired.ts). */
export function useUpdateRequired(): StoreLinks | null {
  return useSyncExternalStore(subscribeUpdateRequired, updateRequiredLinks);
}

/** This phone's store: the App Store on iOS, Google Play elsewhere. */
export function storeLinkFor(links: StoreLinks, os: typeof Platform.OS): string | null {
  return os === "ios" ? links.appStore : links.playStore;
}

function openStore(url: string): void {
  Linking.openURL(url).catch((error: unknown) => reportFailure("update_store_link", error));
}

/**
 * The whole app once the API no longer serves this build: "Update Raylem" and one button
 * to this phone's store, nothing else (the root layout draws it in place of every screen,
 * sign-in included). A refusal that named no store page leaves only the words.
 */
export function UpdateRequired({ links }: { links: StoreLinks }) {
  const { t } = useTranslation();
  const theme = useTheme();
  const store = storeLinkFor(links, Platform.OS);

  // The session may never restore now (the screens that restore it are gone): the launch
  // splash must not wait for it.
  useEffect(() => markLaunchReady("session"), []);

  return (
    <View style={[s.page, { backgroundColor: theme.bg }]} testID="update-required">
      <StatusBar style={theme.isDark ? "light" : "dark"} />
      <StateView
        variant="empty"
        icon="download"
        title={t("update_required.title")}
        message={t("update_required.body")}
        onRetry={store ? () => openStore(store) : undefined}
        retryLabel={t("update_required.action")}
      />
    </View>
  );
}

const s = StyleSheet.create({
  page: { flex: 1 },
});
