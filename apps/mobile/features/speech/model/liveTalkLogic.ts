import { CONSENT_REQUIRED_CODE } from "@/lib/api/consentRefusal";
import { isServiceUnavailable } from "@/lib/api/errorBody";

export type LiveTalkPhase = "idle" | "connecting" | "recording" | "thinking" | "speaking";

export type LiveTalkGate =
  | "ok"
  /** The plan does not include live talk (`not_in_plan`): the paywall. */
  | "upgrade"
  /** The account has not agreed to outside AI services (`consent_required`): the API
   *  client already sent it to the consent step (`lib/api/client.ts`), so nothing else. */
  | "consent"
  /** This month's minutes are used: the status says so, or the server's `live_talk_minutes_used`. */
  | "limit"
  /** Too many requests in a row (the speech limit, the API's own): wait a moment. */
  | "rate_limited"
  /** Voice is paused while provider spend is capped (`voice_spend_cap`). */
  | "paused"
  /** The account reached its own daily usage limit (`user_spend_cap`, a chat turn's cap). */
  | "spent"
  /** This build has no audio recorder: only an update brings live talk. */
  | "unavailable"
  /** The server has live talk switched off (`enabled: false`, `not_available`). */
  | "off"
  /** The call's connection never came up, or dropped: try again. */
  | "connect_failed"
  /** Recall is down for now (its database or Redis, a deploy): try again in a moment. */
  | "outage"
  /** The microphone was refused and the phone shows no more prompts: only Settings can allow it. */
  | "mic_permission"
  /** The microphone was refused, and the phone would show its prompt again. */
  | "mic_declined"
  /** The microphone gave no audio (in use, or missing): the device, not the app's age. */
  | "mic_unavailable"
  /** No chat could be made to save the call's turns to: the call does not start. */
  | "no_chat";

/** Live talk for this user: `remaining` / `limit` are whole minutes this month. */
export type LiveTalkStatus = {
  enabled: boolean;
  entitled: boolean;
  remaining: number;
  limit: number;
  remaining_seconds?: number;
  limit_seconds?: number;
  /** The server refuses a session when fewer seconds than this are left. */
  min_session_seconds?: number;
  /** When the monthly minutes renew (ISO, UTC). */
  resets_at?: string | null;
};

type LiveTalkOrbMode = "listen" | "speak" | "think" | "idle";

/** Visual language for the orb — no on-screen Listening/Speaking copy. */
export function liveTalkOrbMode(phase: LiveTalkPhase): LiveTalkOrbMode {
  if (phase === "recording") return "listen";
  if (phase === "speaking") return "speak";
  if (phase === "thinking" || phase === "connecting") return "think";
  return "idle";
}

export function liveTalkMuteA11yKey(
  muted: boolean,
): "chat.live_talk_mute_a11y" | "chat.live_talk_unmute_a11y" {
  return muted ? "chat.live_talk_unmute_a11y" : "chat.live_talk_mute_a11y";
}

type LiveTalkPhaseA11yKey =
  | "chat.live_talk_listening_a11y"
  | "chat.live_talk_thinking_a11y"
  | "chat.live_talk_speaking_a11y";

/**
 * What a screen reader hears for each phase. The orb shows no Listening or
 * Speaking copy (FEATURES §3); a blind user still needs to know which it is.
 */
export function liveTalkPhaseA11yKey(phase: LiveTalkPhase): LiveTalkPhaseA11yKey | null {
  if (phase === "recording") return "chat.live_talk_listening_a11y";
  if (phase === "thinking") return "chat.live_talk_thinking_a11y";
  if (phase === "speaking") return "chat.live_talk_speaking_a11y";
  return null;
}

export function liveTalkOrbA11yKey(phase: LiveTalkPhase): LiveTalkPhaseA11yKey | "chat.live_talk_a11y" {
  return liveTalkPhaseA11yKey(phase) ?? "chat.live_talk_a11y";
}

/** What the stop button does: it is there (in the mic's place) while a reply is made or spoken. */
export function liveTalkStopA11yKey(
  phase: LiveTalkPhase,
): "chat.live_talk_cancel_a11y" | "chat.live_talk_interrupt_a11y" | null {
  if (phase === "thinking") return "chat.live_talk_cancel_a11y";
  if (phase === "speaking") return "chat.live_talk_interrupt_a11y";
  return null;
}

export function liveTalkGate(status: LiveTalkStatus | null): LiveTalkGate {
  if (!status || !status.enabled) return "off";
  if (!status.entitled || status.limit <= 0) return "upgrade";
  const secondsLeft = status.remaining_seconds ?? status.remaining * 60;
  if (secondsLeft <= 0 || secondsLeft < (status.min_session_seconds ?? 1)) return "limit";
  return "ok";
}

/** Keep a call still connecting only if this open() is still the current one. */
export function liveTalkShouldAttachSession(startedGen: number, currentGen: number): boolean {
  return startedGen === currentGen;
}

/** Close Live Talk when the user opens a different chat from the drawer. */
export function liveTalkShouldCloseOnChatChange(
  boundChatId: string | null,
  nextChatId: string | null,
): boolean {
  return Boolean(boundChatId) && nextChatId !== boundChatId;
}

/**
 * Background: hang up, so no mic stays open and no minutes run. iOS reports
 * "inactive" for Control Center, a notification pulled down and its own microphone
 * prompt, which ended a first call before the user could answer it; leaving the
 * app still passes through "background".
 */
export function liveTalkShouldCloseOnAppState(state: string): boolean {
  return state === "background";
}

/** react-native-webrtc rejects a denied microphone with a plain `{ name, message }`. */
const MIC_DENIED_NAMES = new Set(["NotAllowedError", "SecurityError", "PermissionDeniedError"]);

/** The device refused the microphone; an API error (it has a status) never is. */
function isMicPermissionDenied(error: object): boolean {
  const { name, message } = error as { name?: unknown; message?: unknown };
  if (typeof name === "string" && MIC_DENIED_NAMES.has(name)) return true;
  return typeof message === "string" && /permission denied|not allowed/i.test(message);
}

/**
 * The server's error codes, from the status call or the call's socket (`error` frames), in the
 * call's gates. Every 429 said this month's minutes were used: a rate limit, the spend cap.
 * Only `live_talk_minutes_used` means that.
 */
const CODE_GATES: ReadonlyMap<unknown, LiveTalkGate> = new Map<unknown, LiveTalkGate>([
  ["live_talk_minutes_used", "limit"],
  ["speech_rate_limited", "rate_limited"],
  ["rate_limited", "rate_limited"],
  ["voice_spend_cap", "paused"],
  // The live talk socket's everyone-cap refusal (the REST routes say `voice_spend_cap`).
  ["spend_cap", "paused"],
  ["user_spend_cap", "spent"],
  ["quota_exceeded", "spent"],
  ["not_available", "off"],
  ["not_in_plan", "upgrade"],
  [CONSENT_REQUIRED_CODE, "consent"],
  ["unavailable", "outage"],
  ["chat_not_found", "no_chat"],
  // The live talk socket's: the chat was deleted, here or on another device.
  ["not_found", "no_chat"],
  ["mic_unavailable", "mic_unavailable"],
]);

/** A code's gate; any other code is a call that could not connect or went on. */
export function liveTalkCodeGate(code: string): LiveTalkGate {
  return CODE_GATES.get(code) ?? "connect_failed";
}

export function liveTalkErrorGate(error: unknown): LiveTalkGate {
  // It said "update the app" too; an update changes nothing about the microphone.
  if (error instanceof Error && error.message === "microphone_unavailable") {
    return "mic_unavailable";
  }
  if (!error || typeof error !== "object") return "connect_failed";
  const { status, code } = error as { status?: unknown; code?: unknown };
  if (status === undefined && isMicPermissionDenied(error)) {
    return "mic_permission";
  }
  const gate = CODE_GATES.get(code);
  if (gate) return gate;
  // The API's own request limit names no code: too many requests, never the month's minutes.
  if (status === 429) return "rate_limited";
  if (status === 503 || isServiceUnavailable(error)) return "outage";
  // No answer from Recall, a connection that never came up, an answer it could not use.
  return "connect_failed";
}

// A chat gone ("no_chat") says the plain line, `chat.live_talk_failed`: a line of its own
// read the same in most languages.
type SaidGate = Exclude<LiveTalkGate, "ok" | "upgrade" | "consent" | "mic_permission" | "mic_declined" | "no_chat">;

/** Every other gate said as an error has its own line: an unknown one said "update the app". */
const GATE_MESSAGE_KEYS: Readonly<Record<SaidGate, string>> = {
  limit: "chat.live_talk_limit_body",
  rate_limited: "chat.live_talk_rate_limited",
  paused: "chat.live_talk_paused",
  spent: "chat.user_spend_cap",
  unavailable: "chat.live_talk_unavailable_body",
  off: "chat.live_talk_off",
  connect_failed: "chat.live_talk_connect_failed",
  outage: "common.service_unavailable",
  mic_unavailable: "chat.live_talk_mic_unavailable",
};

/** The line a gate says as a recoverable error; upgrade, consent and the microphone open their own. */
export function liveTalkGateMessageKey(gate: LiveTalkGate): string {
  return (GATE_MESSAGE_KEYS as Partial<Record<LiveTalkGate, string>>)[gate] ?? "chat.live_talk_failed";
}
