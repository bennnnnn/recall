// First: crash reporting is on before any other app module runs (lib/sentryStart.ts).
import "@/lib/sentryStart";
import "@/lib/i18n";
// The caches that listen for app events as they load: loaded at launch, so a photo or chat
// deleted before any of them is first used still reaches their saved copies (metro.config.js
// loads every other import on first use; lib/__tests__/metroBundle.test.ts holds this list).
import "@/features/chat/model/messageCache";
import "@/features/chat/model/chatListCache";
import "@/features/attachments/model/galleryListCache";
import "@/features/memory/model/memoryListCache";
import "@/features/memory/model/memoryDocumentsCache";
// Ends the first run (the box's typed examples) on a new chat's first reply, wherever it comes.
import "@/features/chat/model/firstRun";
// Counts finished replies and asks for a store rating when one is due.
import "@/features/rating/model/storeRating";

import { StatusBar } from "expo-status-bar";
import { usePathname } from "expo-router";
import { useEffect, type ReactNode } from "react";
import { StyleSheet } from "react-native";
import { GestureHandlerRootView } from "react-native-gesture-handler";

import { watchPendingLogouts } from "@/lib/auth/pendingLogout";
import { AuthProvider, readDevicePushToken, useAuthToken } from "@/contexts/AuthContext";
import { NavigationActionsProvider } from "@/contexts/NavigationActions";
import { AppStack } from "@/components/AppStack";
import { AskName } from "@/features/auth/components/AskName";
import { AiConsentRedirect } from "@/features/auth/components/AiConsentRedirect";
import { OpenedDocumentBootstrap } from "@/features/chat/components/OpenedDocumentBootstrap";
import { ChatGoneNotice } from "@/features/chat/components/ChatGoneNotice";
import { ProWelcome } from "@/features/billing/components/ProWelcome";
import { FirstTour } from "@/features/tour/components/FirstTour";
import { ActionFeedbackProvider } from "@/contexts/ActionFeedbackContext";
import { AppearanceProvider } from "@/contexts/AppearanceContext";
import { NetworkProvider } from "@/contexts/NetworkContext";
import { TodosProvider } from "@/features/todos/context/TodosContext";
import { PushNotificationBootstrap } from "@/features/todos/components/PushNotificationBootstrap";
import { ScreenFrame } from "@/components/ScreenFrame";
import { DialogHost } from "@/ui/overlay/DialogHost";
import { preloadFiguresInDevelopment } from "@/components/rich/LazyHeavyRich";
import { useLaunchFonts } from "@/lib/theme/useLaunchFonts";
import { sweepOldPickerCopies } from "@/lib/accountFiles";
import { nameThisBuild } from "@/lib/api/appVersionHeader";
import { appVersion } from "@/lib/appVersion";
import { watchPhoneClock } from "@/lib/datetime/phoneClockSync";
import { boundImageMemoryCache } from "@/lib/images/memoryCache";
import { restoreLaunchPrefs } from "@/lib/launchPrefs";
import { markLaunchReady } from "@/lib/launchSplash";
import { watchMemoryWarnings } from "@/lib/power/memoryRelief";
import { LaunchReveal } from "@/components/LaunchReveal";
import { UnlessUpdateRequired } from "@/components/UpdateRequired";
import { subscribeUnknownLatexCommands } from "@/lib/math/latexNames";
import { reportUnknownLatexCommandName } from "@/lib/sentry";
import { useTheme } from "@/lib/theme/colors";

// Before the first render: the user's appearance, accent and language.
void restoreLaunchPrefs().then(() => markLaunchReady("prefs"));
// Before anything can be picked, so a fresh pick is never in the listing.
void sweepOldPickerCopies();
// Before the first picture decodes: the memory cache keeps what it decodes until told a limit.
boundImageMemoryCache();
// Before the first call: every call to the API names this build (lib/api/appVersionHeader.ts).
nameThisBuild(appVersion());

const markSessionRestored = () => markLaunchReady("session");

function NavigationScope({ children }: { children: ReactNode }) {
  return <NavigationActionsProvider path={usePathname()}>{children}</NavigationActionsProvider>;
}

function RootNavigator() {
  const theme = useTheme();
  const token = useAuthToken();

  return (
    <>
      <StatusBar style={theme.isDark ? "light" : "dark"} />
      <ScreenFrame>
        <AppStack signedIn={Boolean(token)} />
      </ScreenFrame>
    </>
  );
}

/** Every screen and what runs behind them: the app as the API serves it. */
function ServedApp({ fontsReady }: { fontsReady: boolean }) {
  return (
    <ActionFeedbackProvider>
      <AuthProvider onRestored={markSessionRestored}>
        {fontsReady ? (
          <TodosProvider>
            <NavigationScope>
              <NetworkProvider>
                <PushNotificationBootstrap />
                <OpenedDocumentBootstrap />
                <ChatGoneNotice />
                <AiConsentRedirect />
                <RootNavigator />
                <ProWelcome />
                <AskName />
                <FirstTour />
                <DialogHost />
              </NetworkProvider>
            </NavigationScope>
          </TodosProvider>
        ) : null}
      </AuthProvider>
    </ActionFeedbackProvider>
  );
}

export default function RootLayout() {
  const fontsReady = useLaunchFonts();

  // A sign-out the server did not hear (offline) is sent at start, on a return to the app
  // and when the API answers again: here, so it still is under "Update Raylem", which
  // unmounts AuthProvider (the API serves an old build's /auth/logout).
  useEffect(() => watchPendingLogouts(readDevicePushToken), []);

  // Dates follow the phone's zone and 12/24-hour setting as they change.
  useEffect(() => watchPhoneClock(), []);

  // The system short of memory: what the app can rebuild goes (lib/power/memoryRelief.ts).
  useEffect(() => watchMemoryWarnings(), []);

  // A LaTeX command a reply used that the renderer has no entry for: reported by name.
  useEffect(() => subscribeUnknownLatexCommands(reportUnknownLatexCommandName), []);

  // The figures' renderers, in a development build only (see preloadFiguresInDevelopment).
  useEffect(() => preloadFiguresInDevelopment(), []);

  return (
    <GestureHandlerRootView style={styles.root}>
      <AppearanceProvider>
        {/* Once the API no longer serves this build: only "Update Raylem". */}
        <UnlessUpdateRequired>
          <ServedApp fontsReady={fontsReady} />
        </UnlessUpdateRequired>
        <LaunchReveal />
      </AppearanceProvider>
    </GestureHandlerRootView>
  );
}

const styles = StyleSheet.create({
  root: { flex: 1 },
});

/**
 * A crash no screen or section caught (the chat, the sign-in flow, or this
 * layout itself) shows the shared error view in place of the whole app.
 */
export { ScreenErrorBoundary as ErrorBoundary } from "@/components/ScreenErrorBoundary";
