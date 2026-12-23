import { Platform } from "react-native";
import { act, render } from "@testing-library/react-native";

import { NavigationActionsProvider, useNavigationActions } from "@/contexts/NavigationActions";
import { PushNotificationBootstrap } from "@/features/todos/components/PushNotificationBootstrap";
import { handlePushNotificationResponse } from "@/features/notifications/model/pushNotifications";

const mockLast = jest.fn().mockReturnValue(null);
const mockClear = jest.fn();
let mockToken: string | null = "token";
let mockReady = true;
let mockPath = "/";
let mockConsent: string | null = "granted";
let mockValidated = true;
let mockOffline = false;
const mockAddNotificationResponseReceivedListener = jest
  .fn()
  .mockReturnValue({ remove: jest.fn() });
const mockAddNotificationReceivedListener = jest.fn().mockReturnValue({ remove: jest.fn() });

jest.mock("expo-notifications", () => ({
  getLastNotificationResponse: () => mockLast(),
  clearLastNotificationResponse: () => mockClear(),
  addNotificationResponseReceivedListener: (...args: unknown[]) =>
    mockAddNotificationResponseReceivedListener(...args),
  addNotificationReceivedListener: (...args: unknown[]) =>
    mockAddNotificationReceivedListener(...args),
  cancelScheduledNotificationAsync: jest.fn(async () => undefined),
}));
jest.mock("expo-router", () => ({
  useRouter: () => ({ push: jest.fn(), replace: jest.fn() }),
  usePathname: () => mockPath,
  useRootNavigationState: () => mockReady ? { key: "root" } : undefined,
}));
jest.mock("@/contexts/AuthContext", () => ({
  useAuthOptional: () => ({
    token: mockToken,
    user: mockToken ? { id: mockToken, ai_data_consent_at: mockConsent } : null,
    profileValidated: mockValidated,
  }),
}));
jest.mock("@/contexts/NetworkContext", () => ({ useNetwork: () => ({ isOffline: mockOffline }) }));
jest.mock("@/features/notifications/model/pushNotifications", () => ({
  configurePushNotificationHandler: jest.fn(),
  handlePushNotificationResponse: jest.fn().mockResolvedValue(undefined),
}));
jest.mock("@/features/todos/model/todoReminders", () => ({
  cancelTodoReminder: jest.fn(async () => undefined),
}));

describe("PushNotificationBootstrap", () => {
  afterEach(() => {
    Platform.OS = "ios";
    mockLast.mockReset().mockReturnValue(null);
    mockClear.mockClear();
    mockReady = true;
    mockPath = "/";
    mockConsent = "granted";
    mockToken = "token";
    mockValidated = true;
    mockOffline = false;
    mockAddNotificationResponseReceivedListener.mockClear();
    mockAddNotificationReceivedListener.mockClear();
    jest.mocked(handlePushNotificationResponse).mockClear();
    jest.restoreAllMocks();
  });

  it("handles a failed native startup read without an unhandled rejection", async () => {
    const warn = jest.spyOn(console, "warn").mockImplementation(() => {});
    mockLast.mockImplementationOnce(() => { throw new Error("Keychain unavailable"); });
    await render(<PushNotificationBootstrap />);
    await act(async () => {});
    expect(warn).toHaveBeenCalledWith("[notifications] Could not restore startup notification");
    expect(handlePushNotificationResponse).not.toHaveBeenCalled();
  });

  const tap = (identifier: string, date = 1) => ({
    notification: { date, request: { identifier, content: { data: { type: "todo_due", todo_id: identifier } } } },
  });

  it("consumes one tap delivered at launch and through the live listener", async () => {
    mockLast.mockReturnValue(tap("a"));
    await render(<PushNotificationBootstrap />);
    await act(async () => mockAddNotificationResponseReceivedListener.mock.calls[0][0](tap("a")));
    expect(handlePushNotificationResponse).toHaveBeenCalledTimes(1);
    expect(mockClear).toHaveBeenCalledTimes(1);
  });

  it("opens a rescheduled reminder with the same request ID and a new delivery date", async () => {
    mockLast.mockReturnValue(tap("a"));
    await render(<PushNotificationBootstrap />);
    const listener = mockAddNotificationResponseReceivedListener.mock.calls[0][0];
    await act(async () => { listener(tap("a", 2)); listener(tap("a", 2)); });
    expect(handlePushNotificationResponse).toHaveBeenCalledTimes(2);
    expect(mockClear).toHaveBeenCalledTimes(1);
  });

  it.each(["/login", "/onboarding", "/consent", "/"])("holds a protected tap on %s until ready", async (path) => {
    mockLast.mockReturnValue(tap("a"));
    mockPath = path;
    if (path === "/") mockConsent = null;
    const screen = await render(<PushNotificationBootstrap />);
    expect(handlePushNotificationResponse).not.toHaveBeenCalled();
    mockConsent = "granted";
    mockPath = "/";
    await screen.rerender(<PushNotificationBootstrap />);
    expect(handlePushNotificationResponse).toHaveBeenCalledTimes(1);
  });

  // Review of #3163: a cached account shows before /auth/me answers; the tap waits for that
  // answer (the session may be rejected, or consent missing), or acts at once offline.
  it("holds a tap on a cached account until the server confirms it", async () => {
    mockValidated = false;
    mockLast.mockReturnValue(tap("a"));
    const screen = await render(<PushNotificationBootstrap />);
    expect(handlePushNotificationResponse).not.toHaveBeenCalled();
    mockValidated = true;
    await screen.rerender(<PushNotificationBootstrap />);
    expect(handlePushNotificationResponse).toHaveBeenCalledTimes(1);
  });

  // A cold start from a tap whose stored session the server rejects: the tap was bound to the
  // cached account, the 401 signed out, and the tap went with it (review of #3163).
  it("keeps a cached account's tap through a rejected session, for its next sign-in", async () => {
    mockToken = "account-a";
    mockValidated = false;
    mockLast.mockReturnValue(tap("a"));
    const screen = await render(<PushNotificationBootstrap />);
    mockToken = null;
    await screen.rerender(<PushNotificationBootstrap />);
    expect(mockClear).not.toHaveBeenCalled();
    mockToken = "account-a";
    mockValidated = true;
    await screen.rerender(<PushNotificationBootstrap />);
    expect(handlePushNotificationResponse).toHaveBeenCalledTimes(1);
  });

  it("acts on a tap with the cached account when offline", async () => {
    mockValidated = false;
    mockOffline = true;
    mockLast.mockReturnValue(tap("a"));
    await render(<PushNotificationBootstrap />);
    expect(handlePushNotificationResponse).toHaveBeenCalledTimes(1);
  });

  // Review of #3163: the tap claims the navigation, so the automatic plans sheet stays off its screen.
  it("tells the app a tap is moving it", async () => {
    let actions!: ReturnType<typeof useNavigationActions>;
    function Probe() {
      actions = useNavigationActions();
      return null;
    }
    mockLast.mockReturnValue(tap("a"));
    await render(
      <NavigationActionsProvider path="/">
        <Probe />
        <PushNotificationBootstrap />
      </NavigationActionsProvider>,
    );
    expect(handlePushNotificationResponse).toHaveBeenCalledTimes(1);
    expect(actions.pending()).toBe(true);
  });

  // The move is marked as the tap arrives: one held for sign-in still keeps the plans offer off
  // the visit it opened (review of #3163).
  it("marks the move as a tap arrives, before it is acted on", async () => {
    let actions!: ReturnType<typeof useNavigationActions>;
    function Probe() {
      actions = useNavigationActions();
      return null;
    }
    mockValidated = false;
    mockLast.mockReturnValue(tap("a"));
    await render(
      <NavigationActionsProvider path="/">
        <Probe />
        <PushNotificationBootstrap />
      </NavigationActionsProvider>,
    );
    expect(handlePushNotificationResponse).not.toHaveBeenCalled();
    expect(actions.externalSince(0)).toBe(true);
  });

  // A tap held past the arrival mark (waiting for /auth/me, consent or the navigator) is marked
  // again as it is acted on: its move is still the tap's (review of #3163).
  it("marks the move again when a held tap is acted on", async () => {
    let actions!: ReturnType<typeof useNavigationActions>;
    function Probe() {
      actions = useNavigationActions();
      return null;
    }
    const now = jest.spyOn(Date, "now").mockReturnValue(10_000);
    try {
      mockValidated = false;
      mockLast.mockReturnValue(tap("a"));
      const screen = await render(
        <NavigationActionsProvider path="/">
          <Probe />
          <PushNotificationBootstrap />
        </NavigationActionsProvider>,
      );
      now.mockReturnValue(20_000);
      expect(actions.pending()).toBe(false);
      mockValidated = true;
      await screen.rerender(
        <NavigationActionsProvider path="/">
          <Probe />
          <PushNotificationBootstrap />
        </NavigationActionsProvider>,
      );
      expect(handlePushNotificationResponse).toHaveBeenCalledTimes(1);
      expect(actions.pending()).toBe(true);
    } finally {
      now.mockRestore();
    }
  });

  it("keeps the newest tap through sign-in and navigator readiness", async () => {
    mockReady = false;
    mockToken = null;
    mockLast.mockReturnValue(tap("a"));
    const screen = await render(<PushNotificationBootstrap />);
    const listener = mockAddNotificationResponseReceivedListener.mock.calls[0][0];
    await act(async () => { listener(tap("b")); listener(tap("a")); });
    mockToken = "token";
    await screen.rerender(<PushNotificationBootstrap />);
    expect(handlePushNotificationResponse).not.toHaveBeenCalled();
    mockReady = true;
    await screen.rerender(<PushNotificationBootstrap />);
    expect(handlePushNotificationResponse).toHaveBeenCalledTimes(1);
    expect(handlePushNotificationResponse).toHaveBeenCalledWith(expect.anything(), expect.objectContaining({ todo_id: "b" }), "/");
    await screen.unmount();
    await act(async () => listener(tap("c")));
    expect(handlePushNotificationResponse).toHaveBeenCalledTimes(1);
  });

  it("drops a signed-out tap if the first account changes before navigation is ready", async () => {
    mockReady = false;
    mockToken = null;
    mockLast.mockReturnValue(tap("a"));
    const screen = await render(<PushNotificationBootstrap />);
    mockToken = "first";
    await screen.rerender(<PushNotificationBootstrap />);
    mockToken = "second";
    mockReady = true;
    await screen.rerender(<PushNotificationBootstrap />);
    expect(handlePushNotificationResponse).not.toHaveBeenCalled();
    expect(mockClear).toHaveBeenCalledTimes(1);
  });

  it("wires up the response APIs (the phone app has no web target, DEAD-10)", async () => {
    Platform.OS = "ios";
    await render(<PushNotificationBootstrap />);
    expect(mockLast).toHaveBeenCalled();
    expect(mockAddNotificationResponseReceivedListener).toHaveBeenCalled();
    expect(mockAddNotificationReceivedListener).toHaveBeenCalled();
  });
});
