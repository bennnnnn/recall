import { hideSendUpload } from "@/features/chat/model/sendUpload";
import { cancelAccountTransfers } from "@/lib/auth/accountTransfer";
import { resetComposerDraftsForAccount } from "@/features/chat/model/composerDraftReset";
import type { ACCOUNT_DELETED_CODE } from "@/lib/auth/accountDelete";
import { deleteAccountFiles } from "@/lib/accountFiles";
import { clearCachedModels } from "@/lib/models/cache";
import { signOutGoogle } from "@/lib/auth/google";
import { ensureLocale } from "@/lib/i18n";
import { deviceLanguage } from "@/lib/i18n/deviceLanguage";
import { clearImageCaches } from "@/lib/images/imageCaches";
import { releaseAllScreenAwake } from "@/lib/keepAwake";
import { clearQuizAttempts } from "@/lib/lesson/quizAttempts";
import { clearPlayedFigures } from "@/lib/animationPlayback";
import { clearCalculatorPositions } from "@/lib/money/calculatorPositions";
import { clearLinkPreviewCache } from "@/lib/links/preview";
import { clearSvgMathCache } from "@/lib/math/svgMath";
import { clearFenceScanMemo } from "@/lib/fence/scan";
import { clearDisplayDollarsMemo } from "@/lib/markdown/displayDollars";
import { clearSettledMarkdownMemo } from "@/lib/markdown/preprocessStream";
import { publishStreamingDraft } from "@/features/chat/model/streamingDraftStore";
import { forgetSyncRecords } from "@/lib/storage/syncRecords";

/** How a session ended on this phone: the user signed out; the phone could not read the
 * sign-in; the server refused it (expired, or signed out from another device); or the account
 * was deleted (from another phone): nobody signs in to it again, so its drafts go too.
 * Only `signed_out` shows the introduction again (AuthContext's `endSession`): it is the end that
 * may hand the phone to someone else. The introduction is the phone's, seen by whoever holds it,
 * so an account deleted elsewhere keeps it seen, as the other ends do; the next sign-in on this
 * phone is the same person's. Kept so on purpose, as the owner decides (review of #3197). */
export type SessionEnd = "signed_out" | "unreadable" | "rejected" | typeof ACCOUNT_DELETED_CODE;

/** Device/account side effects finish before another account signs in, so it
 * starts with nothing of this one. Every store that can hold an account's data
 * is cleared here or scoped to the session (`lib/__tests__/accountState.test.ts`).
 * Backend session revocation is separate, so an offline server never holds logout UI.
 * `keepDrafts` leaves the composer's saved drafts on disk: the file names the account that
 * wrote them and only that account reads it back, so a session the server ended gives the
 * same account its unsent text after it signs in again, and another account never sees it.
 * The phone keeps one such file: another account's drafts, if it types first, replace them. */
export async function clearSignedOutAccount(
  userId: string | undefined,
  { keepDrafts = false }: { keepDrafts?: boolean } = {},
): Promise<void> {
  // The sign-in screen is drawn in the phone's language, as a launch with no account is: the
  // language was the account's. The next account's own comes with it (contexts/AuthContext.tsx).
  void ensureLocale(deviceLanguage());
  cancelAccountTransfers();
  hideSendUpload();
  resetComposerDraftsForAccount({ keep: keepDrafts });
  clearQuizAttempts();
  // The figures of this account's replies that played through.
  clearPlayedFigures();
  clearCalculatorPositions();
  clearLinkPreviewCache();
  clearSvgMathCache();
  // The replies the markdown passes remembered, and the fences they read.
  clearSettledMarkdownMemo();
  clearFenceScanMemo();
  clearDisplayDollarsMemo();
  publishStreamingDraft(null);
  // A call, a take or a picture of this account's no longer keeps the screen on.
  releaseAllScreenAwake();
  await Promise.allSettled([
    deleteAccountFiles(),
    forgetSyncRecords(),
    import("@/features/chat/model/quotaNudgeDismissal").then(({ resetQuotaNudgeDismissal }) => resetQuotaNudgeDismissal()),
    import("@/features/attachments/model/downloadChatAttachment").then(({ clearLocalAttachmentFileCache }) => clearLocalAttachmentFileCache()),
    // A share the last account left hanging does not hold the next one's.
    import("@/lib/share/file").then(({ resetShareGuard }) => resetShareGuard()),
    import("@/features/attachments/model/attachmentStatusFile").then(({ clearSettledStatuses }) => clearSettledStatuses()),
    // A file another app opened in Recall while this account was signed in, not yet in a composer.
    import("@/features/attachments/model/openedDocument").then(({ clearOpenedDocument }) => clearOpenedDocument()),
    import("@/features/todos/model/todoReminders").then(({ cancelAllTodoReminders }) => cancelAllTodoReminders()),
    import("@/features/chat/model/messageCache").then(({ clearAllCachedChatMessages }) => clearAllCachedChatMessages()),
    import("@/features/attachments/model/attachmentIndexStatus").then(({ clearAttachmentTracking }) => clearAttachmentTracking()),
    import("@/features/speech/model/ttsClipFetch").then(({ clearReadingCache }) => clearReadingCache()),
    // The streaming draft's lines already given their emoji.
    import("@/features/chat/model/emojiPlacement").then(({ clearPlacedDraft }) => clearPlacedDraft()),
    // The unsent text of each chat's composer, kept for the next run.
    ...(keepDrafts ? [] : [
      import("@/features/chat/model/composerDraftFile").then(({ clearSavedComposerDrafts }) => clearSavedComposerDrafts(userId)),
    ]),
    // A reply read aloud stops with the account, and its player closes.
    import("@/features/speech/model/pronunciation").then(({ stopReadingAloud }) => stopReadingAloud()),
    import("@/features/memory/model/memoryListCache").then(({ invalidateMemoriesCache }) => invalidateMemoriesCache()),
    import("@/features/attachments/model/galleryListCache").then(({ invalidateGalleryCache }) => invalidateGalleryCache()),
    import("@/features/chat/model/chatListCache").then(({ invalidateChatListCache }) => invalidateChatListCache()),
    import("@/lib/cache/usageCache").then(({ invalidateUsageCache }) => invalidateUsageCache()),
    // Each of the account's formulas, by whether it is wider than its line.
    import("@/components/rich/mathColumn").then(({ clearFormulaWidthCache }) => clearFormulaWidthCache()),
    import("@/features/notifications/model/pushNotifications").then(({ clearPushSyncRecord }) => clearPushSyncRecord()),
    clearCachedModels(),
    // The lists read with an ETag, kept on disk with it for the next launch's first read.
    import("@/lib/api/validatorFiles").then(({ clearHeldValidators }) => clearHeldValidators()),
    // The account's photos and avatar, kept by expo-image in memory and on disk.
    clearImageCaches(),
    import("@/features/billing/model/purchases").then(({ signOutRevenueCat }) => signOutRevenueCat()),
    // The reminder of this account's free trial: the next account's store sets its own.
    import("@/features/billing/model/trialReminder").then(({ cancelTrialReminder }) => cancelTrialReminder()),
    signOutGoogle(),
    ...(userId ? [
      import("@/features/todos/model/reminderSeen").then(({ clearSeenReminderIds }) => clearSeenReminderIds(userId)),
      import("@/features/todos/model/homeReminderNudges").then(({ clearHomeNudgeState }) => clearHomeNudgeState(userId)),
    ] : []),
  ]);
}
