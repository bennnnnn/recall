import * as Notifications from "expo-notifications";

import { ensureAndroidNotificationChannels, notificationSound } from "@/features/notifications/model/notificationChannels";

let mockExpoGo = false;
jest.mock("@/lib/expoRuntime", () => ({ isExpoGo: () => mockExpoGo }));
jest.mock("expo-notifications", () => ({
  setNotificationChannelAsync: jest.fn(),
  AndroidImportance: { HIGH: 4, DEFAULT: 3 },
  AndroidNotificationVisibility: { PUBLIC: 1, PRIVATE: 2, SECRET: 3 },
}));

describe("notification channels", () => {
  beforeEach(() => {
    jest.clearAllMocks();
    mockExpoGo = false;
  });

  it("creates the reminders channel and the quieter updates channel", async () => {
    await ensureAndroidNotificationChannels({ reminders: "Reminders", updates: "Suggestions and updates" });
    expect(Notifications.setNotificationChannelAsync).toHaveBeenCalledTimes(2);
    expect(Notifications.setNotificationChannelAsync).toHaveBeenCalledWith(
      "recall-reminders-v2",
      expect.objectContaining({ name: "Reminders", importance: 4, sound: "recall_notify.wav" }),
    );
    expect(Notifications.setNotificationChannelAsync).toHaveBeenCalledWith(
      "recall-updates",
      expect.objectContaining({ name: "Suggestions and updates", importance: 3 }),
    );
  });

  // "Your answer is ready" names the user's own question: never on a locked phone's screen
  // (owner, 2026-12-20).
  it("keeps the updates channel's text off a secure lock screen", async () => {
    await ensureAndroidNotificationChannels({ reminders: "Reminders", updates: "Updates" });
    expect(Notifications.setNotificationChannelAsync).toHaveBeenCalledWith(
      "recall-updates",
      expect.objectContaining({ lockscreenVisibility: 2 }),
    );
  });

  it.each([
    [false, "recall_notify.wav"],
    [true, "default"],
  ])("Expo Go %s plays %s, since Expo Go has none of the app's sounds", async (expoGo, sound) => {
    mockExpoGo = expoGo;
    expect(notificationSound()).toBe(sound);
    await ensureAndroidNotificationChannels({ reminders: "Reminders", updates: "Updates" });
    expect(Notifications.setNotificationChannelAsync).toHaveBeenCalledWith(
      "recall-reminders-v2",
      expect.objectContaining({ sound }),
    );
  });
});
