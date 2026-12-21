import { Platform } from "react-native";
import { act, render } from "@testing-library/react-native";

import { PushNotificationBootstrap } from "@/features/todos/components/PushNotificationBootstrap";
import { handlePushNotificationResponse } from "@/features/notifications/model/pushNotifications";

const mockLast = jest.fn().mockReturnValue(null);
const mockClear = jest.fn();
let mockToken: string | null = "token";
let mockReady = true;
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
  usePathname: () => "/",
  useRootNavigationState: () => mockReady ? { key: "root" } : undefined,
}));
jest.mock("@/contexts/AuthContext", () => ({
  useAuthOptional: () => ({ token: mockToken, user: mockToken ? { id: mockToken } : null, loading: false }),
}));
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
    mockToken = "token";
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

  const tap = (identifier: string) => ({
    notification: { request: { identifier, content: { data: { type: "todo_due", todo_id: identifier } } } },
  });

  it("consumes one tap delivered at launch and through the live listener", async () => {
    mockLast.mockReturnValue(tap("a"));
    await render(<PushNotificationBootstrap />);
    await act(async () => mockAddNotificationResponseReceivedListener.mock.calls[0][0](tap("a")));
    expect(handlePushNotificationResponse).toHaveBeenCalledTimes(1);
    expect(mockClear).toHaveBeenCalledTimes(1);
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
