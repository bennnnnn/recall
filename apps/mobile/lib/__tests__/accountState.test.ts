/**
 * Structural guard: after sign-out, the next account starts with nothing of the
 * previous one. Every module-level store (a top-level `let`, an empty `Map`/`Set`,
 * a resource cache, a value store or a cache file) is listed below under how it
 * keeps accounts apart. A new store fails this test until it is listed; a store
 * that can hold an account's data must be cleared in `lib/auth/signOutCleanup.ts` (or
 * the sign-out in `contexts/AuthContext.tsx`), or be scoped to the session.
 */
import * as ts from "typescript";

declare const __dirname: string;

const ROOT = ts.sys.resolvePath(`${__dirname}/../..`);
const PRODUCTION_DIRS = ["app", "components", "contexts", "features", "hooks", "lib", "ui"];
const SIGN_OUT_FILES = ["lib/auth/signOutCleanup.ts", "contexts/AuthContext.tsx"];

const STORE_PATTERNS = [
  /^(?:export )?let (\w+)/,
  /^(?:export )?const (\w+)(?:\s*:[^=]+)?\s*=\s*new (?:Map|Set|WeakMap|WeakSet)(?:<.*>)?\(\s*\)/,
  /^(?:export )?const (\w+)(?:\s*:[^=]+)?\s*=\s*new \w*ResourceCache\b/,
  /^(?:export )?const (\w+)(?:\s*:[^=]+)?\s*=\s*(?:createValueStore|cacheFile|durableFile|createFilePref)\b/,
];

/** Holds an account's data; sign-out calls the named function. */
const CLEARED_AT_SIGN_OUT: Record<string, string> = {
  "features/attachments/model/attachmentStatusFile.ts#settledFile": "clearSettledStatuses",
  "features/speech/model/readAloudSession.ts#controls": "stopReadingAloud",
  "features/speech/model/readAloudSession.ts#readAloudSession": "stopReadingAloud",
  "features/speech/model/readAloudSession.ts#stopper": "stopReadingAloud",
  "features/attachments/model/downloadChatAttachment.ts#cacheGeneration": "clearLocalAttachmentFileCache",
  "features/attachments/model/downloadChatAttachment.ts#cacheRevision": "clearLocalAttachmentFileCache",
  "features/attachments/model/downloadChatAttachment.ts#cachedFiles": "clearLocalAttachmentFileCache",
  "features/attachments/model/downloadChatAttachment.ts#downloadRevisions": "clearLocalAttachmentFileCache",
  "features/attachments/model/downloadChatAttachment.ts#downloadsInFlight": "clearLocalAttachmentFileCache",
  "features/attachments/model/downloadChatAttachment.ts#evicting": "clearLocalAttachmentFileCache",
  "features/attachments/model/downloadChatAttachment.ts#recent": "clearLocalAttachmentFileCache",
  "features/attachments/model/downloadChatAttachment.ts#readers": "clearLocalAttachmentFileCache",
  "features/attachments/model/downloadChatAttachment.ts#localFileCache": "clearLocalAttachmentFileCache",
  "features/attachments/model/downloadChatAttachment.ts#refetch": "clearLocalAttachmentFileCache",
  "features/attachments/model/galleryListCache.ts#resource": "invalidateGalleryCache",
  // The figures of the account's replies that played through, by their content.
  "lib/animationPlayback.ts#playedFigures": "clearPlayedFigures",
  // A file opened in Recall while an account was signed in goes with that account; one that came
  // while no one was signed in is no account's and waits for the next sign-in (openedDocument.ts).
  "features/attachments/model/openedDocument.ts#held": "clearOpenedDocument",
  "features/chat/model/chatListCache.ts#resource": "invalidateChatListCache",
  // Deleted on a sign-out the user chose and when the account was deleted; kept for any other
  // session the server ended, as it names the account that wrote it and only that account reads
  // it back.
  "features/chat/model/composerDraftFile.ts#draftsFile": "clearSavedComposerDrafts",
  // The streaming draft's lines already placed, and settled replies preprocessed whole.
  "features/chat/model/emojiPlacement.ts#placedDraft": "clearPlacedDraft",
  "lib/markdown/preprocessStream.ts#wholeMemo": "clearSettledMarkdownMemo",
  "lib/markdown/displayDollars.ts#lastReading": "clearDisplayDollarsMemo",
  "lib/fence/scan.ts#LOOSE_SCANS": "clearFenceScanMemo",
  "lib/fence/scan.ts#STRICT_SCANS": "clearFenceScanMemo",
  // Forgotten by every reset, the drafts file kept or not.
  "features/chat/model/padMathDrafts.ts#padMathTexts": "resetComposerDraftsForAccount",
  "features/chat/model/draftLogic.ts#knownAssistantChats": "invalidateChatListCache",
  "features/chat/model/messageCache.ts#backgroundAt": "clearAllCachedChatMessages",
  "features/chat/model/messageCache.ts#cancelSave": "clearAllCachedChatMessages",
  "features/chat/model/messageCache.ts#chatClearGenerations": "clearAllCachedChatMessages",
  "features/chat/model/messageCache.ts#clearGeneration": "clearAllCachedChatMessages",
  "features/chat/model/messageCache.ts#diskWrites": "clearAllCachedChatMessages",
  "features/chat/model/messageCache.ts#keptPages": "clearAllCachedChatMessages",
  "features/chat/model/messageCache.ts#unsavedChats": "clearAllCachedChatMessages",
  // A chat's file upload under way: its progress and Cancel (each also names its sign-in).
  "features/chat/model/sendUpload.ts#current": "hideSendUpload",
  "lib/auth/accountTransfer.ts#active": "cancelAccountTransfers",
  "features/speech/model/ttsClipFetch.ts#prefetch": "clearReadingCache",
  "features/chat/model/quotaNudgeDismissal.ts#dismissedDate": "resetQuotaNudgeDismissal",
  "features/memory/model/memoryListCache.ts#resource": "invalidateMemoriesCache",
  "features/todos/model/todoReminders.ts#pending": "cancelAllTodoReminders",
  "features/todos/model/todoReminders.ts#revision": "cancelAllTodoReminders",
  "features/todos/model/todoReminders.ts#scheduledVersions": "cancelAllTodoReminders",
  "lib/auth/session.ts#sessionAccessTokens": "clearToken",
  "lib/auth/session.ts#sessionGeneration": "clearToken",
  "lib/auth/session.ts#storageQueue": "clearToken",
  "features/chat/model/chatListFile.ts#chatListFile": "invalidateChatListCache",
  "lib/cache/usageCache.ts#resource": "invalidateUsageCache",
  // The lists read with an ETag, on disk with their validators (each file names its account too).
  "lib/api/validatorFiles.ts#clearRevision": "clearHeldValidators",
  "lib/api/validatorFiles.ts#pending": "clearHeldValidators",
  "lib/api/validatorFiles.ts#clearing": "clearHeldValidators",
  "lib/api/validatorFiles.ts#chatDeletedAt": "clearHeldValidators",
  "lib/api/validatorFiles.ts#allDeletedAt": "clearHeldValidators",
  "lib/auth/cachedUser.ts#launchSnapshot": "clearCachedUser",
  "lib/auth/cachedUser.ts#cachedUserFile": "clearCachedUser",
  // Only whether a share is busy, but one the last account left hanging must not hold the next's.
  "lib/share/file.ts#shareGeneration": "resetShareGuard",
  "lib/share/file.ts#shareInFlight": "resetShareGuard",
  "lib/lesson/quizAttempts.ts#attempts": "clearQuizAttempts",
  "lib/links/preview.ts#cache": "clearLinkPreviewCache",
  "lib/money/calculatorPositions.ts#positions": "clearCalculatorPositions",
  "components/rich/mathColumn.tsx#scrollsByFormula": "clearFormulaWidthCache",
  "lib/math/svgMath.ts#cache": "clearSvgMathCache",
  "lib/math/svgMath.ts#drawings": "clearSvgMathCache",
  // A call, take or picture the last account left running does not keep the screen on.
  "lib/keepAwake.ts#held": "releaseAllScreenAwake",
  "features/billing/model/purchases.ts#configuredAppUserId": "signOutRevenueCat",
  // A purchase held for approval: signOutRevenueCat takes it off the screen (Android's file,
  // below, stays for the account that made it).
  "features/billing/model/heldPurchase.ts#held": "signOutRevenueCat",
  // Raised at sign-out, so a set-up still running for the account that left records nothing.
  "features/billing/model/purchases.ts#setupGeneration": "signOutRevenueCat",
  "features/billing/model/purchases.ts#storeSetUp": "signOutRevenueCat",
  "features/notifications/model/pushNotifications.ts#lastPushSync": "clearPushSyncRecord",
  // clearPushSyncRecord sets it back to false.
  "features/notifications/model/pushRegistration.ts#registered": "clearPushSyncRecord",
  "features/chat/model/streamingDraftStore.ts#draft": "publishStreamingDraft",
  "lib/storage/syncRecords.ts#locationRecord": "forgetSyncRecords",
  "lib/storage/syncRecords.ts#pushRecord": "forgetSyncRecords",
};

/** Read only by the sign-in session that wrote it (checked against `getSessionGeneration()` or keyed by it). */
const SCOPED_TO_SESSION = [
  "features/account/screens/NotificationsSettingsScreen.tsx#pending",
  "features/attachments/model/attachmentIndexStatus.ts#generation",
  "lib/api/failedCall.ts#failed",
  "features/attachments/model/attachmentIndexStatus.ts#pollers",
  "features/attachments/model/attachmentIndexStatus.ts#settledLoad",
  "features/attachments/model/pendingComposerAttachment.ts#queued",
  "features/notifications/model/pushedQuestion.ts#held",
  // The sign-in the chat saw confirmed, read only while it is the session (cleared at sign-out too).
  "features/attachments/model/openedDocument.ts#confirmedSession",
  "features/chat/drawer/drawer.ts#chatMutationRevisions",
  "features/chat/drawer/drawer.ts#mutationSession",
  "features/chat/model/pageReads.ts#pageReads",
  "features/memory/model/memoryDocumentsCache.ts#resource",
  "features/todos/model/todoMutationState.ts#current",
  // A refresh the clock asked for whose token still looked expired, keyed to the session.
  "lib/api/client.ts#clockDoubt",
  "lib/api/client.ts#lastRefreshed",
  "lib/api/client.ts#refreshInFlight",
  "lib/api/client.ts#refreshRefused",
  "lib/api/client.ts#refreshRejected",
  "lib/api/client.ts#revalidated",
  "lib/productAnalytics.ts#waiting",
];

/** Work in progress for one chat, request or clip, keyed by ids another account never has. */
const IN_FLIGHT = [
  // Upload refunds under way, each with its sign-in; only that sign-in's next upload waits.
  "features/attachments/model/uploadRefunds.ts#refunds",
  // Publishes of a downloaded file to its cache path still under way, each removing itself when
  // done; only cache paths, no account data.
  "features/attachments/model/downloadChatAttachment.ts#publishing",
  // The file statuses asked for this tick, by the token they go out with; sent at once.
  "features/attachments/model/attachmentStatusBatch.ts#queued",
  "features/attachments/model/attachmentStatusBatch.ts#session",
  // What a reply's parsed markdown says about a node, kept with that parse's own nodes.
  "components/markdown/markdownAstHelpers.ts#OPEN_TASK_LISTS",
  "components/markdown/markdownAstHelpers.ts#SOURCES",
  "features/account/model/profilePhoto.ts#generatedPhotos",
  "features/attachments/model/localAttachmentFile.ts#ownedCopies",
  "features/attachments/model/openedDocument.ts#copying",
  "features/chat/drawer/drawer.ts#_pendingTitleChatIds",
  // The chats found gone and said so once, by their server ids.
  "features/chat/model/chatGone.ts#toldChatIds",
  "features/chat/model/draftLogic.ts#emptyChatChecks",
  "features/chat/model/latency.ts#pending",
  "features/chat/model/mutationLock.ts#pendingMutations",
  "features/chat/model/turnOutcome.ts#lastTokenAt",
  "features/chat/model/openedPage.ts#openReads",
  "features/chat/model/turnOutcome.ts#open",
  "features/chat/model/turnOutcome.ts#sendReadyMs",
  "features/chat/model/turnOutcome.ts#sampled",
  "features/chat/model/turnOutcome.ts#tool",
  // Android's purchase waiting at the store, "account|plan|since": loaded only for the account
  // named in it, and kept through a sign-out so that account cannot buy twice (heldPurchase.ts).
  "features/billing/model/heldPurchase.ts#heldFile",
  // The welcome to Pro due, and the accounts welcomed this session: each names its account, and
  // the sheet shows only to the account signed in.
  "features/billing/model/proWelcome.ts#due",
  "features/billing/model/proWelcome.ts#started",
  "features/speech/model/pronunciation.ts#backgroundStop",
  "features/speech/model/pronunciation.ts#cloudPlaybackFinish",
  "features/speech/model/pronunciation.ts#cloudPlayerCleanup",
  "features/speech/model/pronunciation.ts#previewGeneration",
  "features/speech/model/pronunciation.ts#speakGeneration",
  "features/speech/model/pronunciation.ts#ttsAbort",
  "features/speech/model/pronunciation.ts#ttsStartLoggedFor",
  "features/speech/model/pronunciation.ts#ttsTapAt",
  // An ended session's logout still owed to the server, keyed by its own tokens; the next
  // account never reads it, and it must outlive the sign-out that wrote it.
  "lib/auth/pendingLogout.ts#hasPending",
  "lib/auth/pendingLogout.ts#limited",
  "lib/auth/pendingLogout.ts#retrying",
  "lib/auth/pendingLogout.ts#storage",
  "lib/auth/pendingLogout.ts#unsaved",
];

/** No account data: phone settings, native modules, players, listeners, counters, lookup tables. */
const NO_ACCOUNT_DATA = [
  // Whether this phone is past its first chat: a phone's state, no account's.
  "features/chat/model/firstRun.ts#firstRunOver",
  // Which accounts have had their tour on this phone: their ids alone, each asked for its own.
  "features/tour/model/firstTour.ts#toured",
  "features/auth/model/nameAsk.ts#asked",
  // Whether this install has had its ask for notifications at sign-up.
  "features/notifications/hooks/useSignUpNotificationAsk.ts#askedAtSignUp",
  // When this phone last changed Library: a time, read against the storage line's own read.
  "features/attachments/model/libraryChanges.ts#changedAt",
  // When the store's rating prompt is due: how much this phone uses the app, never what is said.
  "features/rating/model/storeRating.ts#ratingUse",
  "features/rating/model/storeRating.ts#waiting",
  "features/rating/model/storeRating.ts#wentWell",
  // A voice saying its name: the same clip for every account; and a count of picks, so only the
  // latest plays.
  "features/speech/model/voicePreview.ts#clips",
  "features/speech/model/voicePreview.ts#pick",
  // A pattern per fence language, and an id per maths formatter function.
  "lib/fence/scan.ts#WORD_PATTERNS",
  "lib/markdown/preprocessStream.ts#formatterIds",
  "lib/markdown/preprocessStream.ts#nextFormatterId",
  "components/LaunchReveal.tsx#played",
  "components/markdown/CodeBlock.tsx#cachedTokenizer",
  "components/markdown/CodeBlock.tsx#tokenStyles",
  "components/rich/LazyHeavyRich.tsx#simulationSizing",
  "components/rich/LazyHeavyRich.tsx#simulationSizingLoad",
  // Each canvas font's digit widths, a property of the face.
  "components/rich/skia/fontRuns.ts#digitCells",
  // The figures' bundled faces, read once a session.
  "components/rich/skia/skiaFont.ts#faces",
  "components/markdown/LinkPreviewTrust.tsx#NO_PREVIEWS",
  "features/attachments/model/attachmentIndexStatus.ts#offline",
  "features/attachments/model/attachmentIndexStatus.ts#stopWatchingNetwork",
  "features/attachments/model/attachments.ts#nativePickerActive",
  "features/attachments/model/attachments.ts#nativePickerGeneration",
  "features/attachments/model/downloadChatAttachment.ts#sweeping",
  "features/attachments/model/downloadChatAttachment.ts#sweepPending",
  "lib/images/decoder.ts#available",
  "features/attachments/model/galleryLayout.ts#layoutPref",
  // How many opened files were taken: a copy a newer one overtook gives way.
  "features/attachments/model/openedDocument.ts#claims",
  // The plans offers' read-and-write queue: the offers file is the phone's, not an account's.
  "features/billing/model/welcomePlans.ts#pending",
  "features/chat/drawer/drawer.ts#_onTitlePendingChange",
  // Whether a live talk call holds the drawer shut: gone with the chat screen.
  "features/chat/drawer/heldTouch.ts#drawerHeld",
  "features/chat/hooks/useMathKeyboardInsert.ts#lastSystemKeyboardHeight",
  "features/chat/model/messageCache.ts#swept",
  "lib/api/validatorFiles.ts#swept",
  "lib/api/validatorFiles.ts#following",
  "lib/api/validatorFiles.ts#deleteMark",
  // The disk store's module, loaded once.
  "lib/api/client.ts#validatorFilesLoad",
  "features/home/model/homeOnScreen.ts#homeOnScreen",
  "features/images/components/dotField.ts#compiled",
  "features/speech/components/fluidOrb.ts#compiled",
  // The realtime mics open now: a closing dictation call leaves the audio session to them.
  "features/speech/model/openMics.ts#open",
  "features/speech/model/liveTalkSfx.ts#cueEpoch",
  // The live talk face listening for the voice's loudness: listeners, no words or account.
  "features/speech/model/liveVoiceLevel.ts#listeners",
  "features/speech/model/liveTalkSfx.ts#cuePlayer",
  "features/speech/model/pronunciation.ts#speechModule",
  "features/speech/model/readAloudSession.ts#chunk",
  "features/speech/model/readAloudSession.ts#clipMs",
  "features/speech/model/readAloudSession.ts#fromClip",
  "features/speech/model/readAloudSession.ts#heardClipsMs",
  "features/speech/model/readAloudSession.ts#lastId",
  // Whether this phone was told what a shared link shows: the phone's, asked once.
  "features/sharing/model/shareChatLink.ts#linkSharingExplained",
  "features/todos/hooks/useLingeringTicks.ts#NONE",
  "features/todos/model/optimisticTodo.ts#optimisticTodoSeq",
  "features/todos/model/reminderAlerts.ts#toldAlertsOff",
  // A counter naming checklist lines made on this phone before the server ids them.
  "features/todos/model/subtasks.ts#nextKey",
  // The offset between the server's clock and the phone's: the phone's, not an account's.
  "lib/api/serverClock.ts#offsetMs",
  "lib/theme/accentPrefs.ts#accentPref",
  "lib/theme/accentRuntime.ts#accent",
  // This build's version and native build: the same for every account.
  "lib/api/appVersionHeader.ts#tag",
  // Whether the API still serves this build, and its store links: the build's, no account's.
  "lib/api/updateRequired.ts#required",
  "lib/api/client.ts#onTokenRefresh",
  "lib/api/client.ts#onTokenRefreshStart",
  "lib/api/client.ts#onUnauthorized",
  "lib/api/consentRefusal.ts#onConsentRequired",
  "lib/theme/appearancePrefs.ts#appearancePref",
  "lib/theme/appearanceRuntime.ts#preference",
  "lib/auth/apple.ts#appleModule",
  "lib/datetime/clockTick.ts#intervalId",
  "lib/datetime/clockTick.ts#listeners",
  "lib/datetime/clockTick.ts#stopFollowingApp",
  "lib/datetime/format.ts#formatters",
  "lib/datetime/format.ts#phoneClock",
  "lib/datetime/format.ts#wallClockFormatters",
  "lib/fence/registry.ts#BY_ID",
  "lib/fence/registry.ts#BY_LANG",
  "lib/foregroundRefresh.ts#away",
  "lib/foregroundRefresh.ts#listeners",
  "lib/foregroundRefresh.ts#subscription",
  "lib/auth/google.ts#configured",
  "lib/auth/google.ts#googleModule",
  "lib/haptics.ts#enabled",
  "lib/hapticsPrefs.ts#hapticsPref",
  // The Expo push token this install last registered: the install's, the same for every account.
  "features/notifications/model/registeredPushToken.ts#known",
  "features/notifications/model/registeredPushToken.ts#writes",
  "lib/launchSplash.ts#deadlinePassed",
  "lib/launchSplash.ts#exited",
  "lib/launchSplash.ts#hidden",
  "lib/launchSplash.ts#ready",
  // How many previews are loading, and a counter raised at sign-out (waiting ones never go).
  "lib/links/preview.ts#generation",
  "lib/links/preview.ts#inFlight",
  "lib/math/svgMath.ts#rendererImpl",
  "lib/math/svgMath.ts#rendererPromise",
  // The words formulas are spoken with, in the app's language, and the ones being spoken.
  "lib/math/speechWords.ts#current",
  "lib/math/spokenFormula.ts#speech",
  "lib/preview/previewPageFile.ts#pageFiles",
  "lib/network/probe.ts#netInfoConfigured",
  // The phone's localization module and whether its failure was said: the same for every account.
  "lib/phoneLocalization.ts#failureSaid",
  "lib/phoneLocalization.ts#localization",
  // Whether the phone saves power (Low Power Mode, Battery Saver), and its one native listener.
  "lib/power/lowPower.ts#failureSaid",
  "lib/power/lowPower.ts#lowPower",
  "lib/power/lowPower.ts#sequence",
  "lib/power/lowPower.ts#shownSequence",
  "lib/power/lowPower.ts#started",
  "lib/power/lowPower.ts#stops",
  "lib/productAnalytics.ts#flushOnBackground",
  "lib/productAnalytics.ts#flushTimer",
  "features/billing/model/purchases.ts#purchasesModule",
  "features/notifications/model/pushNotifications.ts#androidChannelReady",
  // The phone's own no to its notification prompt this launch: the phone's, as its permission is.
  "features/notifications/model/pushNotifications.ts#declinedThisLaunch",
  // The phone's permission ask on screen: the same for every account.
  "features/notifications/model/pushNotifications.ts#nativeRequest",
  "features/notifications/model/pushNotifications.ts#pushTokenFailureReported",
  "lib/network/reconnectRefresh.ts#lostAt",
  // The phone's Reduce Motion setting and who reads it: the same for every account.
  "lib/theme/reduceMotion.ts#readers",
  "lib/theme/reduceMotion.ts#setting",
  "lib/theme/reduceMotion.ts#stopListening",
  "features/scanner/model/switchCue.ts#cueEpoch",
  "features/scanner/model/switchCue.ts#preparing",
  // Cues in their silent warm-up as the scanner opens: the phone's audio, not an account's.
  "features/scanner/model/switchCue.ts#warming",
  // The launch's install check, once a run: the phone's, not an account's.
  "lib/storage/secureStore.ts#installCheck",
  "lib/storage/secureStore.ts#failureReported",
  "lib/storage/secureStore.ts#reinstallCleared",
  // The installation id read running now: the phone's id, the same for every account.
  "lib/installationId.ts#reading",
  "lib/sentry.ts#failedStarts",
  "lib/sentry.ts#sdk",
  "lib/skiaAvailability.ts#cached",
  "lib/speech/voiceAudio.ts#audioModule",
  "lib/speech/voiceAudio.ts#exclusiveMicStop",
  "lib/theme/colors.ts#accented",
  "lib/webView.ts#cachedPreviewWebView",
  "lib/preview/webViewMountQueue.ts#grantedTickets",
  "lib/preview/webViewMountQueue.ts#listeners",
  "lib/preview/webViewMountQueue.ts#nextTicketId",
  // Which mounted blocks keep a WebView, by React ids: no content.
  "lib/preview/webViewResidency.ts#entries",
  "lib/preview/webViewResidency.ts#clock",
  "lib/datetime/zoneReport.ts#inFlight",
  "ui/overlay/dialogs.ts#host",
  // How many full-screen pages show now: the screen's, not an account's.
  "ui/overlay/fullScreenOpen.ts#openPages",
  "ui/overlay/fullScreenOpen.ts#welcomePages",
  // The mounted NetworkProvider's connection check: the phone's connection, not an account's.
  "lib/network/connectionLine.ts#check",
  // The mounted chat's offline card: says the phone's connection, not an account's.
  "lib/network/connectionLine.ts#sayDown",
];

function productionFiles(): string[] {
  return PRODUCTION_DIRS.flatMap((dir) =>
    ts.sys.readDirectory(`${ROOT}/${dir}`, [".ts", ".tsx"], ["**/__tests__/**", "**/vendor/**"]),
  ).filter((file) => !file.endsWith(".d.ts"));
}

function moduleStores(): string[] {
  const stores: string[] = [];
  for (const file of productionFiles()) {
    const relative = file.slice(ROOT.length + 1);
    for (const line of (ts.sys.readFile(file) ?? "").split("\n")) {
      const name = STORE_PATTERNS.map((pattern) => line.match(pattern)?.[1]).find(Boolean);
      if (name) stores.push(`${relative}#${name}`);
    }
  }
  return stores.sort();
}

const listed = [
  ...Object.keys(CLEARED_AT_SIGN_OUT),
  ...SCOPED_TO_SESSION,
  ...IN_FLIGHT,
  ...NO_ACCOUNT_DATA,
];

it("lists every module-level store under how it keeps accounts apart", () => {
  const found = moduleStores();
  const unlisted = found.filter((store) => !listed.includes(store));
  expect({ unlisted, stale: listed.filter((store) => !found.includes(store)) }).toEqual({
    unlisted: [],
    stale: [],
  });
});

it("lists each store once", () => {
  expect(listed.filter((store, index) => listed.indexOf(store) !== index)).toEqual([]);
});

/**
 * Native caches the store scan cannot see: expo-image keeps what it draws on disk (an
 * account's photos, avatar, chat images) unless told otherwise, so any use of it needs
 * its cache cleared at sign-out and sign-in.
 */
const NATIVE_CACHES = [{ keeps: /from "expo-image"/, clear: "clearImageCaches" }];

it("clears every native cache a view keeps an account's pictures in, at sign-out and sign-in", () => {
  const sources = productionFiles().map((file) => ts.sys.readFile(file) ?? "");
  const kept = NATIVE_CACHES.filter(({ keeps }) => sources.some((text) => keeps.test(text)));
  const missing = kept.flatMap(({ clear }) => {
    const calls = new RegExp(`\\b${clear}\\(`);
    return SIGN_OUT_FILES.filter((file) => !calls.test(ts.sys.readFile(`${ROOT}/${file}`) ?? ""))
      .map((file) => `${file}: ${clear}`);
  });
  expect(missing).toEqual([]);
});

it("calls each store's clear function on sign-out", () => {
  const signOut = SIGN_OUT_FILES.map((file) => ts.sys.readFile(`${ROOT}/${file}`) ?? "").join("\n");
  const missing = [...new Set(Object.values(CLEARED_AT_SIGN_OUT))].filter(
    (clear) => !new RegExp(`\\b${clear}\\(`).test(signOut),
  );
  expect(missing).toEqual([]);
});
