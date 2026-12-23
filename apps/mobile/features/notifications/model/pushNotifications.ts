import Constants from "expo-constants";
import * as Notifications from "expo-notifications";
import { type AppStateStatus, Platform } from "react-native";

import type { ActionFeedbackApi } from "@/contexts/actionFeedbackCore";
import { api } from "@/lib/api";
import { waitForPushRemoval } from "@/lib/auth/pushRemoval";
import { getSessionGeneration } from "@/lib/auth/session";
import { FOREGROUND_STALE_MS, isFresh } from "@/lib/cache/freshness";
import { onAppStateChange } from "@/lib/foregroundRefresh";
import { isExpoGo, isPhysicalDevice } from "@/lib/expoRuntime";
import i18n from "@/lib/i18n";
import { getInstallationId } from "@/lib/installationId";
import { trackProductEvent } from "@/lib/productAnalytics";
import {
  ensureAndroidNotificationChannels,
  UPDATES_ANDROID_CHANNELS,
} from "@/features/notifications/model/notificationChannels";
import { isEngagementPush, openEngagementPush } from "@/features/notifications/model/engagementPush";
import { reportRecoverableWarning } from "@/lib/reportRecoverableError";
import { reportFailure } from "@/lib/sentry";
import { devicePushTokenFingerprint } from "@/features/notifications/model/devicePushToken";
import { forgetSyncRecords, recentSyncAt, recordSync } from "@/lib/storage/syncRecords";
import { setRemotePushRegistered } from "@/features/notifications/model/pushRegistration";
import { readRegisteredPushToken, rememberRegisteredPushToken } from "@/features/notifications/model/registeredPushToken";

type AppRouter = {
  push: (href: unknown) => void;
  replace: (href: unknown) => void;
  dismissTo: (href: unknown) => void;
  setParams: (params: Record<string, string | undefined>) => void;
};

let androidChannelReady = false;

export async function getNotificationPermissionGranted(): Promise<boolean> {
  const { status } = await Notifications.getPermissionsAsync();
  return status === "granted";
}

/**
 * Where the permission stands, read without asking: allowed; refused for good (`denied`: only
 * Settings can turn it on); or `askable`, the phone's prompt still unspent.
 */
async function notificationPermissionState(): Promise<"granted" | "denied" | "askable"> {
  const { status, canAskAgain } = await Notifications.getPermissionsAsync();
  if (status === "granted") return "granted";
  return canAskAgain === false ? "denied" : "askable";
}

/**
 * What asking came to: allowed; `declined`, the user said no on the phone's own prompt just now
 * (an answer, never followed by a Settings dialog); or `blocked`, refused before, so the phone
 * shows no prompt and only Settings can turn it on.
 */
type NotificationAsk = "granted" | "declined" | "blocked";
let nativeRequest: Promise<NotificationAsk> | null = null;
// A no on the phone's prompt is an answer: nothing the user did not ask for (a reminder's
// save, a trial reminder) shows the prompt again until the next launch. Android 13+ would
// show it again, and a second no there is for good; iOS would follow it with Settings. The
// Notifications switch, turned on, is the user asking: it may prompt, or offer Settings.
let declinedThisLaunch = false;

/**
 * Asks with the phone's own Allow prompt, at the moment the user does something that needs it
 * (saving a reminder with a time, a trial reminder, the Notifications switch): no dialog of
 * Recall's comes first (owner, 2026-12-19). Concurrent callers share one prompt.
 */
export async function requestNotificationPermission(
  { userAsked = false }: { userAsked?: boolean } = {},
): Promise<NotificationAsk> {
  if (!userAsked && declinedThisLaunch) {
    if ((await notificationPermissionState()) !== "granted") return "declined";
    // Turned on in Settings since the no: the no is spent, and a later off is a block.
    declinedThisLaunch = false;
  }
  if (!nativeRequest) {
    nativeRequest = requestOnce().finally(() => { nativeRequest = null; });
  }
  return nativeRequest;
}

async function requestOnce(): Promise<NotificationAsk> {
  await ensureReminderChannel();
  const state = await notificationPermissionState();
  if (state === "granted") {
    declinedThisLaunch = false;
    return "granted";
  }
  if (state === "denied") return "blocked";
  const { status } = await Notifications.requestPermissionsAsync();
  trackProductEvent("push_permission", {
    status: status === "granted" ? "granted" : "denied",
  });
  declinedThisLaunch = status !== "granted";
  return status === "granted" ? "granted" : "declined";
}

/** Whether an ask the user did not make may still show the phone's prompt this launch: false
 * after a no (the trial reminder is then not promised: nothing would ask). */
export function mayPromptUnasked(): boolean {
  return !declinedThisLaunch;
}

/** For tests: a new launch, whose prompt may be shown again. */
export function resetNotificationAskForTest(): void {
  declinedThisLaunch = false;
}

/** `requestNotificationPermission`, for a caller that needs only whether alerts can show. */
export async function ensureNotificationPermission(): Promise<boolean> {
  return (await requestNotificationPermission()) === "granted";
}

/** The reminders channel push and local reminders share, and the engagement pushes' own,
 * created once per run. */
export async function ensureReminderChannel(): Promise<void> {
  if (Platform.OS !== "android" || androidChannelReady) return;
  await ensureAndroidNotificationChannels({
    reminders: i18n.t("notifications.reminders_channel"),
    updates: i18n.t("notifications.updates_channel"),
  });
  androidChannelReady = true;
}

function resolveEasProjectId(): string | null {
  const fromExtra = Constants.expoConfig?.extra?.eas?.projectId;
  if (typeof fromExtra === "string" && fromExtra.trim()) {
    return fromExtra.trim();
  }
  const fromEas = Constants.easConfig?.projectId;
  if (typeof fromEas === "string" && fromEas.trim()) {
    return fromEas.trim();
  }
  return null;
}

/** Offline is routine: the next sync asks again. */
const TOKEN_NETWORK_ERROR = "ERR_NOTIFICATIONS_NETWORK_ERROR";
let pushTokenFailureReported = false;

function errorCode(error: unknown): string | null {
  if (typeof error !== "object" || error === null || !("code" in error)) return null;
  return typeof error.code === "string" ? error.code : null;
}

/**
 * No token is routine offline, in Expo Go, on a simulator and with notifications denied.
 * Anything else leaves push off while the setting says on, so the user hears it once per
 * app run. Logs carry the error code only: Expo's messages can include the device token.
 */
async function reportPushTokenFailure(
  error: unknown,
  feedback?: ActionFeedbackApi | null,
): Promise<void> {
  const code = errorCode(error);
  if (code === TOKEN_NETWORK_ERROR || isExpoGo() || isPhysicalDevice() === false) return;
  // A permission that cannot be read is not a known routine state.
  if (!(await getNotificationPermissionGranted().catch(() => true))) return;
  console.warn(`[push] no push token: ${code ?? "uncoded error"}`);
  if (!feedback || pushTokenFailureReported) return;
  pushTokenFailureReported = true;
  reportRecoverableWarning(feedback, i18n.t("notifications.push_unavailable"));
}

/**
 * `feedback` is for callers with no failure report of their own (the background sync);
 * the Settings switch reports a failed registration itself.
 */
async function resolveExpoPushToken(
  feedback?: ActionFeedbackApi | null,
): Promise<string | null> {
  const projectId = resolveEasProjectId();
  // Without an EAS project id (Expo Go, a local build) there is no push token: normal there.
  if (!projectId) return null;
  try {
    const tokenData = await Notifications.getExpoPushTokenAsync({ projectId });
    return tokenData.data || null;
  } catch (error) {
    await reportPushTokenFailure(error, feedback);
    return null;
  }
}

// Only the latest push preference may change the registration after an async read.
let pushRevision = 0;
let pendingWrites = Promise.resolve();
function writePush(change: () => Promise<unknown>): Promise<void> {
  const write = pendingWrites.then(async () => { await change(); });
  pendingWrites = write.catch(() => {});
  return write;
}

type PushRegisterResult = "registered" | "skipped" | "no_permission";

/** Register Expo push token with the backend for remote notifications.
 *
 * Gated on ``pushNotificationsEnabled`` (the user's ``push_notifications_enabled``
 * pref): when the user has disabled push, we must NOT register the token —
 * without this gate, the backend would hold a live push token for a user who
 * opted out and keep sending them notifications.
 *
 * It never asks for the OS permission: that is `requestNotificationPermission`, on the user's own
 * step. Without the permission it registers nothing and leaves the account's switch alone
 * (`no_permission`): a cold prompt at launch spent iOS's one ask, and a "Don't allow" there
 * turned reminders off on the server, so allowing them later in Settings brought nothing
 * back. The server skips a user with no device token (todos/due_reminders.py), and the next
 * sync after a grant registers.
 */
export async function registerRemotePushToken(
  apiToken: string,
  pushNotificationsEnabled: boolean,
  feedback?: ActionFeedbackApi | null,
): Promise<PushRegisterResult> {
  if (!pushNotificationsEnabled) {
    ++pushRevision;
    setRemotePushRegistered(false);
    return "skipped";
  }
  const revision = ++pushRevision;
  const session = getSessionGeneration();
  const current = () => revision === pushRevision && session === getSessionGeneration();
  await ensureReminderChannel();
  if (!(await getNotificationPermissionGranted())) {
    if (!current()) return "skipped";
    setRemotePushRegistered(false);
    return "no_permission";
  }

  const expoPushToken = await resolveExpoPushToken(feedback);
  if (!current()) return "skipped";
  if (!expoPushToken) {
    setRemotePushRegistered(false);
    // A simulator can allow and schedule local alerts without a remote push token.
    if (isPhysicalDevice() === false) return "skipped";
    throw new Error("push_token_unavailable");
  }

  const deviceId = await getInstallationId();
  await waitForPushRemoval(apiToken, expoPushToken);
  if (!current()) return "skipped";
  await writePush(async () => {
    if (!current()) return;
    await api.registerPushToken(apiToken, {
      expo_push_token: expoPushToken,
      platform: Platform.OS,
      device_id: deviceId ?? undefined,
      ...(Platform.OS === "android" ? { android_channels: UPDATES_ANDROID_CHANNELS } : {}),
    });
  });
  if (!current()) return "skipped";
  setRemotePushRegistered(true);
  void rememberRegisteredPushToken(expoPushToken);
  return "registered";
}

/**
 * This device's Expo push token, for sign-out to hand the server: the current one while
 * notifications are allowed, else the one this install last registered (`registeredPushToken.ts`),
 * which the server may still hold though the phone has since turned notifications off. Null when
 * this install never registered one (Expo Go, never allowed).
 */
export async function devicePushToken(): Promise<string | null> {
  const current = (await getNotificationPermissionGranted()) ? await resolveExpoPushToken() : null;
  return current ?? readRegisteredPushToken();
}

/** Unregister the Expo push token from the backend.
 *
 * Called when the user disables ``push_notifications_enabled`` — without
 * this, the backend keeps a live push token for a user who opted out and
 * continues sending them notifications. Best-effort: a network failure here
 * doesn't block the pref change (the next foreground sync retries).
 */
export async function unregisterRemotePushToken(
  apiToken: string,
  feedback?: ActionFeedbackApi | null,
): Promise<boolean> {
  const revision = ++pushRevision;
  const session = getSessionGeneration();
  const current = () => revision === pushRevision && session === getSessionGeneration();
  lastPushSync = null;
  // Off means the server stops sending, so the phone takes its reminders back now.
  setRemotePushRegistered(false);
  const expoPushToken = await resolveExpoPushToken(feedback);
  if (!expoPushToken || !current()) return false;
  try {
    await writePush(async () => {
      if (current()) await api.unregisterPushToken(apiToken, { expo_push_token: expoPushToken });
    });
    if (!current()) return false;
    // The server holds it no more: a sign-out has nothing of it to hand over.
    void rememberRegisteredPushToken(null);
    return true;
  } catch (error) {
    reportFailure("push_unregister", error);
    return false;
  }
}

/**
 * The background sync runs on launch, on every access-token refresh (the
 * effect re-attaches hourly) and on every return to the app. Each run asked
 * Expo's push service for the token and posted it to our API. After a sync
 * succeeds for this account and setting, later runs only re-check the OS
 * permission (local) until this long has passed; a failure retries next time.
 * The time is also kept for the account and this install's push token
 * (`lib/storage/syncRecords.ts`, forgotten at sign-in and sign-out), so a cold start
 * inside the window does not register again unless the token changed.
 */
const PUSH_RESYNC_INTERVAL_MS = FOREGROUND_STALE_MS.pushRegistration;
let lastPushSync: { session: number; account: string | undefined; enabled: boolean; at: number } | null = null;

function pushSyncIsFresh(session: number, account: string | undefined, enabled: boolean): boolean {
  if (lastPushSync == null) return false;
  return (
    lastPushSync.session === session &&
    lastPushSync.account === account &&
    lastPushSync.enabled === enabled &&
    isFresh(lastPushSync.at, PUSH_RESYNC_INTERVAL_MS)
  );
}

/** Sign-out: the next sign-in, whoever's, registers this device again. */
export async function clearPushSyncRecord(): Promise<void> {
  ++pushRevision;
  lastPushSync = null;
  setRemotePushRegistered(false);
  await forgetSyncRecords();
}

/**
 * `account` is the signed-in user's id: it also finds a sync an earlier launch
 * made for this sign-in. Another account signing in on this device rebinds the
 * token, so a sync never counts across sign-ins. `feedback` shows a push token
 * failure that is not routine (see reportPushTokenFailure).
 *
 * It never prompts: without the permission it registers nothing, and a return to the app
 * after the user allowed notifications (in Settings, or a reminder's ask) registers then.
 */
export function attachPushForegroundSync(
  apiToken: string | null,
  pushNotificationsEnabled: boolean,
  account?: string,
  feedback?: ActionFeedbackApi | null,
): () => void {
  if (!apiToken) return () => {};
  const session = getSessionGeneration();

  if (!pushNotificationsEnabled) ++pushRevision;
  const syncNow = async () => {
    const revision = pushRevision;
    const current = () => session === getSessionGeneration() && revision === pushRevision;
    const enabled = pushNotificationsEnabled;
    // Not allowed (yet): nothing to register, and nothing to ask the push service for.
    if (enabled && !(await getNotificationPermissionGranted())) {
      if (!current()) return;
      lastPushSync = null;
      return setRemotePushRegistered(false);
    }
    // The saved record's key: the setting and the token it registered, so a
    // token the push service rolled since registers again.
    let savedKey: string | null = null;
    if (!pushSyncIsFresh(session, account, enabled) && account) {
      const device = await devicePushTokenFingerprint();
      if (device !== null) {
        savedKey = `${enabled ? "on" : "off"}:${device}`;
        const at = await recentSyncAt("push", account, PUSH_RESYNC_INTERVAL_MS, savedKey);
        if (!current()) return;
        if (at !== null) lastPushSync = { session, account, enabled, at };
      }
    }
    if (!current()) return;
    if (pushSyncIsFresh(session, account, enabled)) {
      // Turning the permission off in Settings must still reach the server.
      if (!enabled) return setRemotePushRegistered(false);
      // A sync an earlier launch made, and still allowed (read above): the server holds this token.
      return setRemotePushRegistered(true);
    }
    lastPushSync = null;
    const remember = () => {
      // A sync that finishes after sign-out must not vouch for the next sign-in.
      if (session !== getSessionGeneration()) return;
      const at = Date.now();
      lastPushSync = { session, account, enabled, at };
      if (account && savedKey !== null) void recordSync("push", account, savedKey, at);
    };
    if (enabled) {
      if ((await registerRemotePushToken(apiToken, true, feedback)) === "registered") remember();
    } else if (await unregisterRemotePushToken(apiToken, feedback)) {
      remember();
    }
  };
  const sync = () => {
    void syncNow().catch(() => {});
  };

  // Register when enabled, unregister when disabled — so toggling the pref
  // actually stops (or starts) backend delivery, not just OS permission.
  sync();

  return onAppStateChange((state: AppStateStatus) => {
    if (state === "active") sync();
  });
}

type PushData = {
  run_id?: unknown;
  type?: string;
  screen?: string;
  focus?: string;
  todo_id?: string;
  profile_id?: string;
  topic?: string;
  // An engagement push (`engagementPush.ts`).
  kind?: string;
  chat_id?: string;
  question?: string;
};

/** Push when the target is a different screen; replace when already on it so
 * repeated taps never stack duplicate copies of the same route. */
function navigateToTarget(
  router: AppRouter,
  currentPathname: string | null,
  href: string | { pathname: string; params?: Record<string, string> },
): void {
  const target = typeof href === "string" ? href : href.pathname;
  if (currentPathname && currentPathname === target) {
    router.replace(href);
  } else {
    router.push(href);
  }
}

/** Navigate when the user taps a push notification. */
export async function handlePushNotificationResponse(
  router: AppRouter,
  data: PushData | undefined,
  currentPathname?: string | null,
): Promise<void> {
  if (!data) return;
  const current = currentPathname ?? null;

  const chatId = openEngagementPush(data);
  if (chatId) {
    // The one chat screen: switched in place, or the stack back down to it. A second one
    // pushed over Settings or Library shared the first one's streaming slot, title listener
    // and drafts file (as `libraryOpenChatHref`).
    if (current === "/") router.setParams({ chatId, highlightMessage: undefined });
    else router.dismissTo({ pathname: "/", params: { chatId } });
    return;
  }

  if (data.type === "todo_due" || data.type === "todo_reminder" || data.screen === "todos") {
    navigateToTarget(router, current, {
      pathname: "/todos",
      params: data.todo_id ? { highlight: data.todo_id } : {},
    });
  }
}

export function configurePushNotificationHandler(): void {
  void ensureReminderChannel();
  Notifications.setNotificationHandler({
    handleNotification: async (notification) => {
      // In the app already: an engagement push (`engagementPush.ts`) has nothing to say.
      const shown = !isEngagementPush(notification.request.content.data as Record<string, unknown> | undefined);
      return { shouldShowBanner: shown, shouldShowList: shown, shouldPlaySound: shown, shouldSetBadge: false };
    },
  });
}
