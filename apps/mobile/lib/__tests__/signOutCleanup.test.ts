/** Sign-out leaves nothing of the account for the next one (see accountState.test.ts). */
import { request } from "@/lib/api/client";
import { clearPushSyncRecord } from "@/features/notifications/model/pushNotifications";
import { quizAttempt, saveQuizAttempt } from "@/lib/lesson/quizAttempts";
import { playedThrough, rememberPlayedFigure } from "@/lib/animationPlayback";
import { fetchLinkPreview } from "@/lib/links/preview";
import { latexToSvgMath, peekSvgMath, setSvgMathRendererForTest } from "@/lib/math/svgMath";
import { clearSignedOutAccount } from "@/lib/auth/signOutCleanup";
import { getStreamingDraft, publishStreamingDraft } from "@/features/chat/model/streamingDraftStore";
import { resetQuotaNudgeDismissal } from "@/features/chat/model/quotaNudgeDismissal";
import { forgetSyncRecords } from "@/lib/storage/syncRecords";
import { clearSettledStatuses } from "@/features/attachments/model/attachmentStatusFile";
import { clearOpenedDocument } from "@/features/attachments/model/openedDocument";
import { clearSavedComposerDrafts } from "@/features/chat/model/composerDraftFile";
import { resetComposerDraftsForAccount } from "@/features/chat/model/composerDraftReset";
import { Image } from "expo-image";
import { ensureLocale } from "@/lib/i18n";
import { resetShareGuard } from "@/lib/share/file";
import { holdScreenAwake } from "@/lib/keepAwake";
import { heldAwakeTags } from "@/lib/__tests__/support/screenAwake";
import { deactivateKeepAwake } from "expo-keep-awake";

const mockFiles: Record<string, string[]> = {};
const mockDeleted: string[] = [];

jest.mock("expo-file-system/legacy", () => ({
  cacheDirectory: "file:///cache/",
  readDirectoryAsync: jest.fn(async (directory: string) => {
    if (!(directory in mockFiles)) throw new Error("no such directory");
    return mockFiles[directory];
  }),
  deleteAsync: jest.fn(async (path: string) => {
    mockDeleted.push(path);
  }),
}));
jest.mock("@/lib/api/client", () => ({
  request: jest.fn(async () => ({ url: "https://a.example", title: "A", description: null, domain: "a.example" })),
}));
jest.mock("@/features/notifications/model/pushNotifications", () => ({ clearPushSyncRecord: jest.fn(async () => undefined) }));
jest.mock("@/lib/auth/session", () => ({ getToken: jest.fn(async () => "token") }));
jest.mock("@/lib/models/cache", () => ({ clearCachedModels: jest.fn(async () => undefined) }));
jest.mock("@/lib/storage/syncRecords", () => ({ forgetSyncRecords: jest.fn(async () => undefined) }));
jest.mock("@/lib/auth/google", () => ({ signOutGoogle: jest.fn(async () => undefined) }));
jest.mock("@/features/chat/model/composerDraftReset", () => ({ resetComposerDraftsForAccount: jest.fn() }));
jest.mock("@/features/chat/model/quotaNudgeDismissal", () => ({ resetQuotaNudgeDismissal: jest.fn() }));
jest.mock("@/features/attachments/model/downloadChatAttachment", () => ({ clearLocalAttachmentFileCache: jest.fn() }));
jest.mock("@/features/attachments/model/attachmentStatusFile", () => ({ clearSettledStatuses: jest.fn() }));
jest.mock("@/features/attachments/model/openedDocument", () => ({ clearOpenedDocument: jest.fn() }));
jest.mock("@/lib/share/file", () => ({ resetShareGuard: jest.fn() }));
jest.mock("@/features/todos/model/todoReminders", () => ({ cancelAllTodoReminders: jest.fn() }));
jest.mock("@/features/chat/model/messageCache", () => ({ clearAllCachedChatMessages: jest.fn() }));
jest.mock("@/features/chat/model/composerDraftFile", () => ({ clearSavedComposerDrafts: jest.fn() }));
jest.mock("@/features/memory/model/memoryListCache", () => ({ invalidateMemoriesCache: jest.fn() }));
jest.mock("@/features/attachments/model/galleryListCache", () => ({ invalidateGalleryCache: jest.fn() }));
jest.mock("@/features/chat/model/chatListCache", () => ({ invalidateChatListCache: jest.fn() }));
jest.mock("@/lib/cache/usageCache", () => ({ invalidateUsageCache: jest.fn() }));
jest.mock("@/components/rich/mathColumn", () => ({ clearFormulaWidthCache: jest.fn() }));
jest.mock("@/features/billing/model/purchases", () => ({ signOutRevenueCat: jest.fn() }));
jest.mock("@/features/billing/model/trialReminder", () => ({ cancelTrialReminder: jest.fn() }));
jest.mock("@/features/todos/model/reminderSeen", () => ({ clearSeenReminderIds: jest.fn() }));
jest.mock("@/features/todos/model/homeReminderNudges", () => ({ clearHomeNudgeState: jest.fn() }));
jest.mock("expo-image", () => ({
  Image: { clearMemoryCache: jest.fn(async () => true), clearDiskCache: jest.fn(async () => true) },
}));
jest.mock("expo-keep-awake", () => ({
  activateKeepAwakeAsync: jest.fn(async () => undefined),
  deactivateKeepAwake: jest.fn(async () => undefined),
}));
jest.mock("@/lib/i18n", () => ({ ensureLocale: jest.fn(async () => undefined) }));
jest.mock("@/lib/i18n/deviceLanguage", () => ({ deviceLanguage: () => "fr" }));

beforeEach(() => {
  mockDeleted.length = 0;
  for (const key of Object.keys(mockFiles)) delete mockFiles[key];
  jest.clearAllMocks();
});

it("forgets the quiz answers, link previews, maths, played figures and the reply still streaming", async () => {
  saveQuizAttempt("quiz-fence", { picked: 2, checked: true });
  rememberPlayedFigure("simulation-fence");
  await fetchLinkPreview("https://a.example");
  setSvgMathRendererForTest(() => "<mjx-container><svg width=\"1ex\" height=\"1ex\"></svg></mjx-container>");
  await latexToSvgMath("x^2", false);
  expect(peekSvgMath("x^2", false)).not.toBeUndefined();
  publishStreamingDraft({ content: "Your test results say" });

  await clearSignedOutAccount("user-1");

  expect(quizAttempt("quiz-fence")).toBeUndefined();
  expect(playedThrough("simulation-fence")).toBe(false);
  expect(peekSvgMath("x^2", false)).toBeUndefined();
  expect(getStreamingDraft()).toBeNull();
  await fetchLinkPreview("https://a.example");
  expect(request).toHaveBeenCalledTimes(2);
  // The server forgets the device's push token with the session.
  expect(clearPushSyncRecord).toHaveBeenCalled();
  expect(resetQuotaNudgeDismissal).toHaveBeenCalled();
  // The next sign-in registers for push and reads the location afresh.
  expect(forgetSyncRecords).toHaveBeenCalled();
  // The files' names and statuses this account's chats showed.
  expect(clearSettledStatuses).toHaveBeenCalled();
  // A file another app opened in Recall under this account, not yet in a composer.
  expect(clearOpenedDocument).toHaveBeenCalled();
  // A share the last account left hanging does not hold the next one's.
  expect(resetShareGuard).toHaveBeenCalled();
  // The unsent text of each chat's composer: this account's file only.
  expect(clearSavedComposerDrafts).toHaveBeenCalledWith("user-1");
});

it("keeps the saved drafts when the server ended the session: the file names its account", async () => {
  await clearSignedOutAccount("user-a", { keepDrafts: true });
  expect(clearSavedComposerDrafts).not.toHaveBeenCalled();
  // What is held in memory still goes: the next account to sign in may be another.
  expect(resetComposerDraftsForAccount).toHaveBeenCalledWith({ keep: true });
});

it("forgets the account's photos, which expo-image keeps in memory and on disk", async () => {
  await clearSignedOutAccount("user-1");
  expect(Image.clearMemoryCache).toHaveBeenCalledTimes(1);
  expect(Image.clearDiskCache).toHaveBeenCalledTimes(1);
});

it("lets the screen sleep: a call, take or picture of the account's keeps it on no longer", async () => {
  holdScreenAwake("live-talk:a");
  holdScreenAwake("picture:b");
  await clearSignedOutAccount("user-1");
  expect(heldAwakeTags()).toEqual([]);
  expect(jest.mocked(deactivateKeepAwake).mock.calls).toEqual([["live-talk:a"], ["picture:b"]]);
});

it("takes away the reminder of this account's free trial", async () => {
  const { cancelTrialReminder } = jest.requireMock("@/features/billing/model/trialReminder") as {
    cancelTrialReminder: jest.Mock;
  };
  await clearSignedOutAccount("user-1");
  expect(cancelTrialReminder).toHaveBeenCalledTimes(1);
});

it("draws the sign-in screen in the phone's language, as a launch with no account does", async () => {
  await clearSignedOutAccount("user-1");
  expect(ensureLocale).toHaveBeenCalledWith("fr");
});

it("deletes the account's export, previews, read-aloud audio and PDFs, and nothing else", async () => {
  mockFiles["file:///cache/"] = [
    "raylem-export-1.json",
    "recall-preview-2.html",
    "recall-tts-3.mp3",
    "cached-user.json",
    "recall-scanner-switch-left.wav",
    "Print",
  ];
  mockFiles["file:///cache/Print/"] = ["0A1B.pdf", "notes.txt"];
  // Voice recordings expo-audio wrote (iOS, Android): never kept past sign-out (LEAK-04).
  mockFiles["file:///cache/ExpoAudio/"] = ["recording-1.m4a", "other.caf"];
  mockFiles["file:///cache/Audio/"] = ["recording-2.m4a"];

  await clearSignedOutAccount("user-1");

  expect(mockDeleted.sort()).toEqual([
    "file:///cache/Audio/recording-2.m4a",
    "file:///cache/ExpoAudio/recording-1.m4a",
    "file:///cache/Print/0A1B.pdf",
    // expo-sharing's iOS staging folder, deleted whole.
    "file:///cache/expo-sharing-tmp/",
    "file:///cache/raylem-export-1.json",
    "file:///cache/recall-preview-2.html",
    "file:///cache/recall-tts-3.mp3",
    // The lists' bodies and ETags kept for the next launch (lib/api/validatorFiles.ts), whole.
    "file:///cache/revalidated/",
  ]);
});

it("still clears memory when the cache directory cannot be read", async () => {
  saveQuizAttempt("quiz-fence", { picked: 1, checked: false });
  await clearSignedOutAccount(undefined);
  expect(quizAttempt("quiz-fence")).toBeUndefined();
  // Only the folders go whose paths need no listing: the staging folder and the kept bodies.
  expect(mockDeleted.sort()).toEqual(["file:///cache/expo-sharing-tmp/", "file:///cache/revalidated/"]);
});
