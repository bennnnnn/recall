// Review of #3149: nothing held the root layout to UnlessUpdateRequired. Removing the
// wrapper, or moving it inside AuthProvider, passed every test while the forced update
// never showed. The real RootLayout is drawn here with its providers stubbed.
import type { ReactNode } from "react";
import { act, render, screen } from "@testing-library/react-native";

import { readDevicePushToken } from "@/contexts/AuthContext";
import { watchPendingLogouts } from "@/lib/auth/pendingLogout";
import RootLayout from "@/app/_layout";
import { noteUpdateRequired, resetUpdateRequiredForTest } from "@/lib/api/updateRequired";

const pass = ({ children }: { children?: ReactNode }) => children ?? null;

jest.mock("@/lib/auth/pendingLogout", () => ({ watchPendingLogouts: jest.fn() }));
jest.mock("@/lib/sentryStart", () => ({}));
jest.mock("@/lib/i18n", () => ({}));
jest.mock("@/features/chat/model/messageCache", () => ({}));
jest.mock("@/features/chat/model/chatListCache", () => ({}));
jest.mock("@/features/attachments/model/galleryListCache", () => ({}));
jest.mock("@/features/memory/model/memoryListCache", () => ({}));
jest.mock("@/features/memory/model/memoryDocumentsCache", () => ({}));
jest.mock("@/features/chat/model/firstRun", () => ({}));
jest.mock("@/features/rating/model/storeRating", () => ({}));
jest.mock("expo-status-bar", () => ({ StatusBar: () => null }));
jest.mock("expo-router", () => ({ usePathname: () => "/" }));
jest.mock("react-native-gesture-handler", () => ({ GestureHandlerRootView: pass }));
jest.mock("@/contexts/AuthContext", () => ({
  readDevicePushToken: jest.fn(),
  AuthProvider: ({ children }: { children: ReactNode }) => {
    const { Text: Shown } = jest.requireActual("react-native");
    return (
      <>
        <Shown>signed-in app</Shown>
        {children}
      </>
    );
  },
  useAuthToken: () => null,
}));
jest.mock("@/components/AppStack", () => ({ AppStack: () => null }));
jest.mock("@/features/auth/components/AiConsentRedirect", () => ({ AiConsentRedirect: () => null }));
jest.mock("@/features/chat/components/OpenedDocumentBootstrap", () => ({ OpenedDocumentBootstrap: () => null }));
jest.mock("@/features/chat/components/ChatGoneNotice", () => ({ ChatGoneNotice: () => null }));
jest.mock("@/features/billing/components/ProWelcome", () => ({ ProWelcome: () => null }));
jest.mock("@/features/auth/components/AskName", () => ({ AskName: () => null }));
jest.mock("@/features/tour/components/FirstTour", () => ({ FirstTour: () => null }));
jest.mock("@/contexts/ActionFeedbackContext", () => ({ ActionFeedbackProvider: pass }));
jest.mock("@/contexts/AppearanceContext", () => ({ AppearanceProvider: pass }));
jest.mock("@/contexts/NetworkContext", () => ({ NetworkProvider: pass }));
jest.mock("@/features/todos/context/TodosContext", () => ({ TodosProvider: pass }));
jest.mock("@/features/todos/components/PushNotificationBootstrap", () => ({ PushNotificationBootstrap: () => null }));
jest.mock("@/components/ScreenFrame", () => ({ ScreenFrame: pass }));
jest.mock("@/ui/overlay/DialogHost", () => ({ DialogHost: () => null }));
jest.mock("@/components/rich/LazyHeavyRich", () => ({ preloadFiguresInDevelopment: () => () => undefined }));
jest.mock("@/lib/theme/useLaunchFonts", () => ({ useLaunchFonts: () => true }));
jest.mock("@/lib/accountFiles", () => ({ sweepOldPickerCopies: jest.fn(async () => undefined) }));
jest.mock("@/lib/images/memoryCache", () => ({ boundImageMemoryCache: jest.fn() }));
jest.mock("@/lib/launchPrefs", () => ({ restoreLaunchPrefs: jest.fn(async () => undefined) }));
jest.mock("@/lib/launchSplash", () => ({ markLaunchReady: jest.fn() }));
jest.mock("@/components/LaunchReveal", () => ({ LaunchReveal: () => null }));
jest.mock("@/lib/datetime/phoneClockSync", () => ({ watchPhoneClock: () => () => undefined }));
jest.mock("@/lib/math/latexNames", () => ({ subscribeUnknownLatexCommands: () => () => undefined }));
jest.mock("@/components/ScreenErrorBoundary", () => ({ ScreenErrorBoundary: () => null }));
jest.mock("@/lib/sentry", () => ({ reportFailure: jest.fn(), reportUnknownLatexCommandName: jest.fn() }));

afterEach(() => resetUpdateRequiredForTest());

it("draws only the update screen, no provider, once the API refuses this build", async () => {
  const stop = jest.fn();
  jest.mocked(watchPendingLogouts).mockReturnValue(stop);
  const view = await render(<RootLayout />);
  expect(screen.getByText("signed-in app")).toBeTruthy();
  await act(async () => {
    noteUpdateRequired(JSON.stringify({ detail: { code: "update_required", message: "old" } }));
  });
  expect(screen.getByTestId("update-required")).toBeTruthy();
  // AuthProvider (and every provider inside the wrapper) is gone, so nothing asks again.
  expect(screen.queryByText("signed-in app")).toBeNull();
  expect(watchPendingLogouts).toHaveBeenCalledTimes(1);
  expect(watchPendingLogouts).toHaveBeenCalledWith(readDevicePushToken);
  expect(stop).not.toHaveBeenCalled();
  await view.unmount();
  expect(stop).toHaveBeenCalledTimes(1);
});
