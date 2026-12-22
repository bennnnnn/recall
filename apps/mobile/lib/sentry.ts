/**
 * Optional Sentry: a no-op when EXPO_PUBLIC_SENTRY_DSN is unset. Same rule as
 * the API's (apps/api/app/core/sentry.py): an event carries what broke, never
 * what the user wrote, what the model answered, a request body or a token.
 *
 * The SDK starts as the app's code starts (`lib/sentryStart.ts`, the root layout's
 * first import), before the first render: a crash in a module's first run, or in the
 * first seconds after a bad update, is reported, and the native SDK's crash handler is
 * on from then. Without a DSN the SDK is never loaded. A report made before the start
 * waits in a short queue and is sent once the SDK is up. A start that throws is tried
 * once more when the launch is idle; when that fails too, Sentry stays off for the
 * session and the queue is dropped.
 */

import type { Breadcrumb, ErrorEvent } from "@sentry/react-native";

import { isServerUnreachable } from "@/lib/api/deadline";
import { isRequestId } from "@/lib/api/requestId";
import type { FenceId } from "@/lib/fence/registry";
import type { FenceRefusal, FenceReportName } from "@/lib/fence/reports";
import { scheduleIdleTask } from "@/lib/scheduleIdle";
import { trimTrailing } from "@/lib/textRuns";

type SentrySdk = typeof import("@sentry/react-native");

/** The SDK once `init` has run. */
let sdk: SentrySdk | null = null;

/** A start that throws is tried once more when the launch is idle, then given up. */
const MAX_STARTS = 2;
let failedStarts = 0;

/** A crash loop before init keeps only the first few; a minor report takes at most half. */
const MAX_EARLY_REPORTS = 10;
const MAX_EARLY_MINOR_REPORTS = MAX_EARLY_REPORTS / 2;
const earlyReports: ((sentry: SentrySdk) => void)[] = [];

function configuredDsn(): string | undefined {
  return process.env.EXPO_PUBLIC_SENTRY_DSN?.trim() || undefined;
}

const SENSITIVE_HEADERS = new Set([
  "authorization",
  "cookie",
  "set-cookie",
  "x-api-key",
  "x-forwarded-authorization",
]);

// Bearer tokens, JWTs (our access tokens), Live Talk's ek_ secret, provider keys.
const SECRET_PATTERNS: readonly RegExp[] = [
  /\bBearer\s+[A-Za-z0-9._~+/=-]+/gi,
  /\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]+/g,
  /\b(?:ek|sk|rk)_[A-Za-z0-9_-]{8,}/g,
];

/** Errors can quote what they choked on; keep the start, which says what broke. */
const MAX_ERROR_TEXT = 300;

export function redactSecrets(text: string): string {
  let out = text;
  for (const pattern of SECRET_PATTERNS) out = out.replace(pattern, "[REDACTED]");
  return out.length > MAX_ERROR_TEXT ? `${out.slice(0, MAX_ERROR_TEXT)}…` : out;
}

function withoutQuery(url: unknown): unknown {
  return typeof url === "string" ? url.split(/[?#]/, 1)[0] : url;
}

/** Console lines can hold chat text; network crumbs keep only method, path and status. */
export function scrubBreadcrumb(breadcrumb: Breadcrumb): Breadcrumb | null {
  if (breadcrumb.category === "console") return null;
  const data = breadcrumb.data;
  if (!data) return breadcrumb;
  const kept: Record<string, unknown> = {};
  for (const key of ["method", "status_code", "url", "from", "to", "request_id"]) {
    if (key in data) kept[key] = key === "url" ? withoutQuery(data[key]) : data[key];
  }
  return { ...breadcrumb, data: kept };
}

/**
 * Drop bodies, query strings, cookies, auth headers, extras and user fields. An API
 * refusal's call id becomes the event's `request_id` tag, the API's log lines' own id.
 */
export function scrubSentryEvent(
  event: ErrorEvent,
  hint?: { originalException?: unknown },
): ErrorEvent | null {
  const requestId = (hint?.originalException as { requestId?: unknown } | null | undefined)
    ?.requestId;
  if (isRequestId(requestId)) event.tags = { ...event.tags, request_id: requestId };
  const request = event.request;
  if (request) {
    delete request.data;
    delete request.cookies;
    request.query_string = undefined;
    request.url = withoutQuery(request.url) as string | undefined;
    for (const name of Object.keys(request.headers ?? {})) {
      if (SENSITIVE_HEADERS.has(name.toLowerCase()) && request.headers) {
        request.headers[name] = "[REDACTED]";
      }
    }
  }
  delete event.extra;
  if (event.user) event.user = event.user.id ? { id: event.user.id } : undefined;
  if (event.message) event.message = redactSecrets(event.message);
  for (const exception of event.exception?.values ?? []) {
    if (exception.value) exception.value = redactSecrets(exception.value);
  }
  if (event.breadcrumbs) {
    event.breadcrumbs = event.breadcrumbs
      .map(scrubBreadcrumb)
      .filter((crumb): crumb is Breadcrumb => crumb !== null);
  }
  return event;
}

/**
 * Requests that carry Sentry's trace headers: our API's, and no one else's. On a phone
 * the SDK's default is every URL, so OpenAI's realtime call, Google's connectivity check
 * and each storage upload carried the DSN's public key, the environment and a trace id
 * (`baggage` and `sentry-trace`, about 200 bytes).
 */
function apiTraceTargets(apiUrl: string): RegExp[] {
  const origin = trimTrailing(apiUrl, (ch) => ch === "/").replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  return [new RegExp(`^${origin}(?:[/?#]|$)`)];
}

/**
 * Which builds an event came from: the update channel the build listens on, which
 * eas.json names after its profile (`production`, `preview`, `development`). A release
 * build with no channel was built by hand (`pnpm ios:sim`), so it is `local`.
 */
export function sentryEnvironment(channel: string | null): string {
  return channel?.trim() || "local";
}

/** The build's update channel; a build that cannot say still reports, as `local`. */
function buildChannel(): string | null {
  try {
    // eslint-disable-next-line @typescript-eslint/no-require-imports -- with the SDK, only with a DSN
    return (require("@/lib/appVersion") as typeof import("@/lib/appVersion")).updateChannel();
  } catch {
    return null;
  }
}

/**
 * Loads and starts the SDK once, at once; does nothing without a DSN.
 *
 * `release` and `dist` stay the SDK's own (the bundle id, version and build): the names
 * a store build's Xcode and Gradle steps upload its source maps under. An over-the-air
 * update's maps are matched by Debug ID instead (metro.config.js writes one into every
 * bundle and its map; mobile-update.yml uploads them), so they need no release.
 */
export function initMobileSentry(): void {
  const dsn = configuredDsn();
  if (!dsn || sdk || failedStarts >= MAX_STARTS) return;
  try {
    /* eslint-disable @typescript-eslint/no-require-imports -- loaded only with a DSN, and
       at once: an import() starts it a turn later, after the modules it should watch */
    const Sentry = require("@sentry/react-native") as SentrySdk;
    const { getApiUrl } = require("@/lib/config") as typeof import("@/lib/config");
    /* eslint-enable @typescript-eslint/no-require-imports */
    Sentry.init({
      dsn,
      enabled: !__DEV__,
      environment: sentryEnvironment(buildChannel()),
      tracesSampleRate: 0.1,
      tracePropagationTargets: apiTraceTargets(getApiUrl()),
      sendDefaultPii: false,
      beforeSend: scrubSentryEvent,
      beforeBreadcrumb: scrubBreadcrumb,
      // iOS's own network crumbs keep each request's query (`/search?q=…`) and go into a
      // native crash report without passing beforeSend. The JS fetch crumbs say the same,
      // scrubbed.
      enableNetworkBreadcrumbs: false,
    });
    sdk = Sentry;
    for (const report of earlyReports.splice(0)) report(Sentry);
  } catch (error) {
    // The app goes on without it. There is no Sentry to tell, so the console is told.
    failedStarts += 1;
    console.warn("Sentry could not start", error);
    if (failedStarts < MAX_STARTS) {
      // One more try once the launch is idle (a native module not ready yet), and the
      // queued reports go then.
      scheduleIdleTask(initMobileSentry);
    } else {
      // Off for this session: the queued reports have nowhere to go, and none queue now.
      earlyReports.length = 0;
    }
  }
}

/**
 * Where a boundary sits: a reply's markdown, its plain-text last resort, a chat row, the
 * follow-up questions under a reply, the composer's drawn maths draft and its live value, a
 * route, the HTML preview, or one block of a reply (reported by `reportFenceCrash`).
 */
export type BoundaryArea =
  | "markdown"
  | "markdown_fallback"
  | "message_row"
  | "related_prompts"
  | "math_draft"
  | "screen"
  | "html_preview"
  | "fence";

/**
 * A render crash an error boundary kept inside one message or one screen (one
 * block of a reply is `reportFenceCrash`). The boundary shows its fallback either way;
 * this only reports it, and only when Sentry is configured (before the SDK is
 * up, it waits in the queue). The component stack names components, never
 * their text; `screen` is the route's file path (`memory/[key]`), never its
 * values.
 */
export function reportBoundaryError(
  boundary: BoundaryArea,
  error: Error,
  componentStack?: string | null,
  screen?: string,
): void {
  report((Sentry) => {
    Sentry.captureException(error, {
      tags: screen ? { boundary, screen } : { boundary },
      contexts: componentStack ? { react: { componentStack } } : undefined,
    });
  });
}

/**
 * The stored sign-in was there but was no session (cut short, or not a token
 * pair), so the launch cleared it and opened on sign-in. The event is that fact
 * alone, to count how often it happens: never the record, a token or whose it
 * was. A keychain that cannot be read yet, or a network error, is not this:
 * that launch keeps the sign-in and offers Retry and Sign out.
 */
export function reportCorruptSessionCleared(): void {
  report((Sentry) => {
    Sentry.captureMessage("Stored sign-in was not a session; cleared at launch", {
      level: "warning",
      tags: { area: "stored_session" },
    });
  });
}

/**
 * A call to our API that failed: a crumb with its method, path (no query, which can
 * hold what the user searched), status and id, so the next report names the call.
 * Before the SDK is up there is nowhere to put it, and it is dropped.
 */
export function noteApiFailure(
  method: string,
  path: string,
  status: number | null,
  requestId: string,
): void {
  try {
    sdk?.addBreadcrumb({
      category: "api",
      level: "warning",
      message: "API call failed",
      data: {
        method,
        url: withoutQuery(path),
        status_code: status ?? undefined,
        request_id: requestId,
      },
    });
  } catch {
    // Best effort: the caller gets the call's own response or error, never this one.
    return;
  }
}

/**
 * Sent at once when the SDK is up; before that it waits in the short queue. A minor
 * report (a refused fence, a handled failure) waits only while the queue is under half
 * full, so a crash at launch still has room.
 */
function report(capture: (sentry: SentrySdk) => void, minor = false): void {
  if (sdk) {
    capture(sdk);
    return;
  }
  const room = minor ? MAX_EARLY_MINOR_REPORTS : MAX_EARLY_REPORTS;
  // Nothing waits once the start has been given up: it would never be sent.
  if (!configuredDsn() || failedStarts >= MAX_STARTS || earlyReports.length >= room) return;
  earlyReports.push(capture);
}

const HOUR_MS = 60 * 60_000;

/**
 * Whether a report may go: one per key every `repeatMs`, and `perHour` in all, so a long
 * chat of broken fences or a read failing in a loop cannot flood Sentry.
 */
function reportLimit(repeatMs: number, perHour: number): (key: string) => boolean {
  const lastSent = new Map<string, number>();
  let sent: number[] = [];
  return (key) => {
    const now = Date.now();
    const last = lastSent.get(key);
    if (last !== undefined && now - last < repeatMs) return false;
    sent = sent.filter((at) => now - at < HOUR_MS);
    if (sent.length >= perHour) return false;
    lastSent.set(key, now);
    sent.push(now);
    return true;
  };
}

/** A class name or a kind that is one word, never a sentence the error quoted. */
const SAFE_NAME = /^[A-Za-z][A-Za-z0-9_]{0,39}$/;
/** A refusal's code (`rate_limited`, a store's numeric code), never a sentence. */
const SAFE_CODE = /^[A-Za-z0-9_.-]{1,40}$/;

/**
 * The frames of `error`'s stack. The stack opens with the message, which can run over
 * several lines and hold one that reads like a frame ("  at noon"): everything up to the
 * message's end is cut before the frames are kept.
 */
function stackFrames(error: Error): string[] {
  let stack = error.stack ?? "";
  const message = error.message;
  const end = message ? stack.indexOf(message) : -1;
  if (end >= 0) stack = stack.slice(end + message.length);
  return stack.split("\n").filter((line) => /^\s+at /.test(line));
}

/**
 * `error` with its message replaced by `label`: its class and stack frames, which say
 * where it broke, and none of the text it carried (a parser's error can quote the body
 * it choked on; a refusal, the server's words about what was sent).
 */
function withoutMessage(error: unknown, label: string): Error {
  const name = error instanceof Error && SAFE_NAME.test(error.name) ? error.name : "Error";
  const out = new Error(label);
  out.name = name;
  out.stack = [`${name}: ${label}`, ...(error instanceof Error ? stackFrames(error) : [])].join("\n");
  return out;
}

/** A maths draft's crash reports once per error class a minute, ten an hour in all. */
const mathDraftCrashAllowed = reportLimit(60_000, 10);

/**
 * The composer's drawn maths or its live value threw (`MathDraftPreview`, `MathLiveAnswer`).
 * The boundary resets on each key, so a draft that keeps throwing would report on every key:
 * this sends one a minute per error class, ten an hour, without the message, which can quote
 * the draft.
 */
export function reportMathDraftCrash(error: unknown, componentStack?: string | null): void {
  const reported = withoutMessage(error, "Math draft render failed");
  if (!mathDraftCrashAllowed(reported.name)) return;
  report((Sentry) => {
    Sentry.captureException(reported, {
      tags: { boundary: "math_draft" },
      contexts: componentStack ? { react: { componentStack } } : undefined,
    });
  });
}

/** A fence crash reports once per fence and error class a minute, twenty an hour in all. */
const fenceCrashAllowed = reportLimit(60_000, 20);

/**
 * A fence's block threw while it was built or drawn (`renderFence`, `FenceErrorBoundary`).
 * The block falls back either way; this reports it, tagged with the fence's registry id
 * or the kind of block it was drawn as (`lib/fence/reports.ts`), never the tag the reply
 * wrote. The error goes without its message, which can quote the fence's body.
 */
export function reportFenceCrash(
  fence: FenceReportName,
  error: unknown,
  componentStack?: string | null,
): void {
  const reported = withoutMessage(error, "Fence render failed");
  if (!fenceCrashAllowed(`${fence}:${reported.name}`)) return;
  report((Sentry) => {
    Sentry.captureException(reported, {
      tags: { boundary: "fence", fence },
      contexts: componentStack ? { react: { componentStack } } : undefined,
    });
  });
}

/** A refused fence reports once per fence and reason an hour, ten an hour in all. */
const fenceRefusalAllowed = reportLimit(HOUR_MS, 10);

/**
 * The phone would not draw a fence: which one and why (`lib/fence/reports.ts`), nothing
 * of its body. The block shows its own fallback either way.
 */
export function reportFenceRefused(fence: FenceId, reason: FenceRefusal): void {
  if (!fenceRefusalAllowed(`${fence}:${reason}`)) return;
  report((Sentry) => {
    Sentry.captureMessage("Fence refused", {
      level: "warning",
      tags: { area: "fence_refused", fence, reason },
      fingerprint: ["fence_refused", fence, reason],
    });
  }, true);
}

/** A LaTeX command is reported once a day per name, ten an hour in all. */
const unknownLatexAllowed = reportLimit(24 * HOUR_MS, 10);
/** A command's name is letters (`\foo`); anything else is not a name and is not sent. */
const LATEX_COMMAND_NAME = /^[A-Za-z]{1,40}$/;

/**
 * A reply used a LaTeX command the phone's renderer has no entry for
 * (`subscribeUnknownLatexCommands`, `lib/math/latexNames.ts`): it drew the argument and
 * not the command. The report names the command alone, never the maths around it.
 */
export function reportUnknownLatexCommandName(name: string): void {
  if (!LATEX_COMMAND_NAME.test(name) || !unknownLatexAllowed(name)) return;
  report((Sentry) => {
    Sentry.captureMessage("Unknown LaTeX command", {
      level: "info",
      tags: { area: "latex_unknown", command: name },
      fingerprint: ["latex_unknown", name],
    });
  }, true);
}

/**
 * Where something failed after the app handled it (a toast, the draft given back, the
 * page on screen kept, the launch going on).
 */
export type FailureArea =
  /** The login screen's ask whether the store-review sign-in is on (its email link). */
  | "email_sign_in_offered"
  | "chat_create"
  | "chat_load"
  | "chat_refresh"
  | "chat_page"
  /** A new chat's one read of its title; the drawer reads it with the list instead. */
  | "chat_title"
  /** A thumb up or down on a reply (`useMessageFeedback`). */
  | "message_feedback"
  /** The user's Stop over SSE could not reach the server: the stream closes as a drop. */
  | "chat_stop"
  | "attachment_upload"
  /** A long paste could not be written as its file; it stays text in the composer. */
  | "paste_attachment"
  /** A PDF already downloaded into the cache could not be read back to build its viewer's page. */
  | "pdf_preview"
  | "paywall_load"
  | "purchase"
  | "purchase_restore"
  | "purchase_sync"
  /** The account read again after a refusal for a limit, to word it by the server's plan. */
  | "plan_reread"
  /** The reminder a day before a free trial ends could not be set. */
  | "trial_reminder"
  /** Settings could not read how much the Library keeps; the Storage row shows no value. */
  | "library_storage"
  /** The server's half of a sign-out, or the record of one still owed (lib/auth/pendingLogout.ts). */
  | "sign_out"
  /**
   * The app store could not be read, or sold no plan. The sheet says so and offers a retry;
   * an outage otherwise looks like a store with nothing to sell (code-health audit CLAR-08).
   */
  | "store"
  /** A figure's bundled label face could not be read; it is read again (`skiaFont.ts`). */
  | "figure_font"
  /** The connection check a failed request asked for threw; the failure is worded as Raylem
   * not answering (`noAnswerKey`). */
  | "connection_check"
  /** A failed launch's connection check threw, taken as online (the sign-in line shows, or the
   * launch is tried again), or its link watcher could not load (`AuthLoadingShell`). */
  | "startup_connection"
  /** A refusal's body could not be read for its code (an account deleted, a consent asked); it
   * is taken as an ordinary refusal. */
  | "refusal_body_unreadable"
  /** The account read asking why the session was refused (a refresh refused, or a 401 whose
   * reason was cut off) failed unexpectedly (no answer is not reported); the session ends with no
   * reason. */
  | "refusal_ask_failed"
  /** The native splash refused `hide` at launch; the reveal plays anyway. */
  | "launch_splash_hide"
  /** Android's splash refused `setOptions`; the launch waits out the native fade instead. */
  | "launch_splash_set_options"
  /** Pause or resume of a reading aloud failed (a clip's player gone, the phone's voice refusing). */
  | "read_aloud_control"
  /** The glass module could not say whether this phone draws Liquid Glass; the plain surface draws. */
  | "glass_effect"
  /** A voice picked in Settings → Voice could not say its name; the pick is saved anyway. */
  | "voice_preview"
  /**
   * Turning push off could not remove this phone's token from the server. The switch still
   * turns off and the next sync tries again; the call failing on every phone once went unseen.
   */
  | "push_unregister"
  /** Continue under a cut-off reply could not be sent; the button comes back to try again. */
  | "reply_continue"
  /**
   * A live dictation's call could not be made (the composer recorded the clip instead) or
   * dropped mid-take (what was heard landed).
   */
  | "live_dictation"
  /**
   * A live talk call's part failed and the call went on: a frame it could not read or send, a
   * clip it could not write or release, a recording it could not stop.
   */
  | "live_talk"
  /** The launch's install check (reinstall, or the secure store's one-time move) could not run; the next call tries again. */
  | "install_check"
  /** The secure store could not read or keep this install's id; push registers without one. */
  | "installation_id"
  /** A durable file (an unsent draft, the purchase hold) could not be read or written (`lib/storage/durableFile.ts`). */
  | "durable_file"
  /** The push token this install registered could not be read or kept in the secure store. */
  | "push_token_store"
  /** The screen could not be kept on (or let sleep) for a call, a take or a picture. */
  | "keep_awake"
  /** The live talk screen's code could not load ahead of a tap; the tap loads it again. */
  | "live_talk_load"
  /** The OS could not say whether a screen reader is on; the landing's slides stay still. */
  | "screen_reader_setting"
  /**
   * A list's body and ETag kept on disk for the next launch (`lib/api/validatorFiles.ts`) could
   * not be read or written; that read downloads the whole body, as before there were any.
   */
  | "validator_file";

/** A handled failure reports once per area and kind every ten minutes, twenty an hour in all. */
const failureAllowed = reportLimit(10 * 60_000, 20);

/** What kind of failure: its class, an HTTP status, a refusal's code. Never its text. */
function failureTags(area: FailureArea, error: unknown): Record<string, string> {
  const fields = (typeof error === "object" && error !== null ? error : {}) as {
    name?: unknown;
    status?: unknown;
    code?: unknown;
    reason?: unknown;
  };
  const name = typeof fields.name === "string" && SAFE_NAME.test(fields.name) ? fields.name : "unknown";
  const tags: Record<string, string> = { area, error: name };
  if (typeof fields.status === "number" && Number.isInteger(fields.status)) {
    tags.status = String(fields.status);
  }
  const code = typeof fields.code === "string" || typeof fields.code === "number"
    ? String(fields.code)
    : fields.reason;
  if (typeof code === "string" && SAFE_CODE.test(code)) tags.code = code;
  return tags;
}

/**
 * A user's action that failed and was handled on screen: where (`area`) and what kind
 * of failure, as tags, with the stack but never the error's text. A call that found no
 * API (offline, a timeout), one cancelled, and one a sign-out overtook are not reported:
 * the connection banner and the next sign-in own those.
 */
export function reportFailure(area: FailureArea, error: unknown): void {
  const name = (error as { name?: unknown } | null | undefined)?.name;
  if (isServerUnreachable(error) || name === "SessionChangedError") return;
  const tags = failureTags(area, error);
  if (!failureAllowed(Object.values(tags).join(":"))) return;
  const requestId = (error as { requestId?: unknown } | null | undefined)?.requestId;
  const reported = withoutMessage(error, `${area} failed`);
  report((Sentry) => {
    Sentry.captureException(reported, {
      level: "warning",
      tags: isRequestId(requestId) ? { ...tags, request_id: requestId } : tags,
      fingerprint: ["handled_failure", ...Object.values(tags)],
    });
  }, true);
}
