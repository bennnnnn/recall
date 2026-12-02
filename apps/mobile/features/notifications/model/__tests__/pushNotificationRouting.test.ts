// The token this install last registered (a device file): none here.
jest.mock("@/features/notifications/model/registeredPushToken", () => ({
  readRegisteredPushToken: async () => null,
  rememberRegisteredPushToken: async () => undefined,
}));
jest.mock("@/lib/api", () => ({
  api: {
    registerPushToken: jest.fn(),
    unregisterPushToken: jest.fn(),
    recordProductEvents: jest.fn(),
    updateMe: jest.fn(),
  },
}));

// Analytics reads the session's token when it sends.
jest.mock("@/lib/auth/session", () => ({
  getToken: jest.fn(async () => "tok"),
  getSessionGeneration: () => 1,
}));

jest.mock("@/lib/storage/cacheFile", () => ({
  cacheFile: () => ({ read: async () => null, write: async () => undefined, clear: async () => undefined }),
}));

jest.mock("@/lib/installationId", () => ({
  getInstallationId: jest.fn().mockResolvedValue("dev-1"),
}));

jest.mock("expo-constants", () => ({
  __esModule: true,
  default: { expoConfig: { extra: { eas: { projectId: "p1" } } } },
}));

jest.mock("expo-notifications", () => ({
  getPermissionsAsync: jest.fn(),
  requestPermissionsAsync: jest.fn(),
  setNotificationChannelAsync: jest.fn(),
  getExpoPushTokenAsync: jest.fn(),
  setNotificationHandler: jest.fn(),
}));

jest.mock("react-native", () => ({
  Platform: { OS: "ios" },
  AppState: { addEventListener: () => ({ remove: jest.fn() }) },
}));

jest.mock("@/lib/storage/syncRecords", () => ({ recentSyncAt: jest.fn(), recordSync: jest.fn() }));

import * as Notifications from "expo-notifications";

import {
  configurePushNotificationHandler,
  handlePushNotificationResponse,
} from "@/features/notifications/model/pushNotifications";
import { takePushedQuestion } from "@/features/notifications/model/pushedQuestion";

function fakeRouter() {
  return { push: jest.fn(), replace: jest.fn(), dismissTo: jest.fn(), setParams: jest.fn() };
}

describe("handlePushNotificationResponse: retired kinds", () => {
  it.each(["email_suggestion", "calendar_nudge"])(
    "ignores a retired %s push still in the notification tray",
    async (type) => {
      const router = fakeRouter();
      await handlePushNotificationResponse(router, { type });
      expect(router.push).not.toHaveBeenCalled();
      expect(router.replace).not.toHaveBeenCalled();
    },
  );
});

describe("handlePushNotificationResponse: already on target", () => {
  it("replaces instead of stacking a duplicate route", async () => {
    const router = fakeRouter();
    await handlePushNotificationResponse(
      router,
      { type: "todo_due", todo_id: "t1" },
      "/todos",
    );
    expect(router.push).not.toHaveBeenCalled();
    expect(router.replace).toHaveBeenCalledWith({
      pathname: "/todos",
      params: { highlight: "t1" },
    });
  });
});

describe("handlePushNotificationResponse: engagement pushes", () => {
  const CHAT = "0190a1b2-c3d4-7e5f-8a9b-0c1d2e3f4a5b";

  it.each(["answer_ready", "pick_up", "lesson", "follow_up"])("a %s push opens its chat", async (kind) => {
    const router = fakeRouter();
    await handlePushNotificationResponse(router, { kind, chat_id: CHAT }, "/todos");
    // Back down to the one chat screen, never a second one pushed over To-do.
    expect(router.dismissTo).toHaveBeenCalledWith({ pathname: "/", params: { chatId: CHAT } });
    expect(router.push).not.toHaveBeenCalled();
  });

  it("switches the chat screen in place when it is already showing", async () => {
    const router = fakeRouter();
    await handlePushNotificationResponse(router, { kind: "pick_up", chat_id: CHAT }, "/");
    expect(router.setParams).toHaveBeenCalledWith({ chatId: CHAT, highlightMessage: undefined });
    expect(router.push).not.toHaveBeenCalled();
    expect(router.replace).not.toHaveBeenCalled();
  });

  it("holds a follow-up's question for that chat's composer, once", async () => {
    await handlePushNotificationResponse(
      fakeRouter(),
      { kind: "follow_up", chat_id: CHAT, question: "Is there a night train?" },
      "/",
    );
    expect(takePushedQuestion("another-chat")).toBeNull();
    expect(takePushedQuestion(CHAT)).toBe("Is there a night train?");
    expect(takePushedQuestion(CHAT)).toBeNull();
  });

  it("holds no question for any other kind", async () => {
    await handlePushNotificationResponse(fakeRouter(), { kind: "pick_up", chat_id: CHAT, question: "Hi?" }, "/");
    expect(takePushedQuestion(CHAT)).toBeNull();
  });

  it.each([
    [{ kind: "pick_up", chat_id: "../chats" }],
    [{ kind: "pick_up" }],
    [{ kind: "something_else", chat_id: CHAT }],
  ])("opens nothing for %j", async (data) => {
    const router = fakeRouter();
    await handlePushNotificationResponse(router, data, "/todos");
    expect(router.push).not.toHaveBeenCalled();
    expect(router.replace).not.toHaveBeenCalled();
  });
});

// A reply that finished while another chat was open: the user is in the app, so it is not shown.
describe("configurePushNotificationHandler", () => {
  it.each([
    [{ kind: "answer_ready", chat_id: "c" }, false],
    [{ kind: "pick_up", chat_id: "c" }, false],
    [{ type: "todo_reminder", todo_id: "t" }, true],
  ])("shows %j in the foreground: %s", async (data, shown) => {
    configurePushNotificationHandler();
    const handler = jest.mocked(Notifications.setNotificationHandler).mock.calls.at(-1)?.[0];
    const behavior = await handler?.handleNotification({ request: { content: { data } } } as never);
    expect(behavior).toMatchObject({ shouldShowBanner: shown, shouldShowList: shown, shouldPlaySound: shown });
  });
});
