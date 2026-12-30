/**
 * Live talk's one socket to Raylem's API (`/ws/live-talk/{chat_id}`): the user's finished
 * utterances go up, as the words the call's transcriber wrote (`listen`: the server opens that
 * OpenAI session with the phone's offer and keeps its secret) or as recorded clips the server
 * transcribes, and the server answers each with its transcript, the reply's voice a sentence at
 * a time, and the turn's saved rows. No provider key or secret reaches the phone.
 *
 * The frames, both ways, are the server's `modules/speech/live_socket.py`. No reconnect: a socket that
 * drops ends the call, which the user starts again with one tap.
 */
import type { EarlySpeech } from "@/features/speech/model/liveStreamEar";
import { withAppVersion } from "@/lib/api/appVersionHeader";
import { liveTalkWebSocketUrl } from "@/lib/api/connectivity";
import { CONSENT_REQUIRED_CODE, notifyConsentRequired } from "@/lib/api/consentRefusal";
import { newRequestId, withRequestId } from "@/lib/api/requestId";
import type { Message } from "@/lib/api/types";
import { reportFailure } from "@/lib/sentry";

const WS_OPEN = 1;
/** The socket and its `ready` both come within this, or the call does not start. */
const LIVE_TALK_CONNECT_TIMEOUT_MS = 10_000;
/**
 * After `end`: the server's two 20 s waits (the transcriber, then a turn still saving), and a
 * margin. The server sends that turn's `turn_end`, then `status`, then closes; closed a second
 * after `end`, the phone lost that `turn_end` and kept the turn's placeholders until a reload.
 */
const LIVE_TALK_END_WAIT_MS = 45_000;

/** `live_listen`: whether the call streams to a transcriber (an older server sends none). */
type LiveTalkReady = { type: "ready"; remaining_seconds: number; limit_seconds: number; live_listen?: boolean };

export type LiveTalkFrame =
  | LiveTalkReady
  /** What the user has said so far, written at a pause: `id` is the utterance's (`early`). */
  | { type: "words"; id: string; text: string }
  | { type: "transcript"; turn_id: string; text: string }
  | { type: "no_speech"; turn_id: string }
  | { type: "audio"; turn_id: string; seq: number; audio_base64: string; content_type: string; levels?: number[]; text: string }
  | {
      type: "turn_end";
      turn_id: string;
      interrupted: boolean;
      user_message: Message | null;
      assistant_message: Message | null;
      remaining_seconds: number;
      /** A sentence could not be voiced: the voice stopped there, and the rest is written. */
      voice_cut_short?: boolean;
    }
  | { type: "status"; remaining_seconds: number; limit_seconds: number }
  | { type: "error"; turn_id?: string | null; code: string; message?: string; ends_call: boolean }
  | { type: "listen_answer"; sdp: string }
  | { type: "listen_failed" };

const FRAME_TYPES = new Set<string>([
  "ready", "words", "transcript", "no_speech", "audio", "turn_end", "status", "error",
  "listen_answer", "listen_failed",
]);

/** A server frame, or null for one this phone does not know. */
function parseLiveTalkFrame(raw: unknown): LiveTalkFrame | null {
  if (typeof raw !== "string") return null;
  try {
    const data = JSON.parse(raw) as { type?: unknown };
    if (!data || typeof data !== "object" || typeof data.type !== "string") return null;
    return FRAME_TYPES.has(data.type) ? (data as LiveTalkFrame) : null;
  } catch (error) {
    reportFailure("live_talk", error);
    return null;
  }
}

type LiveTalkTurnUpload = {
  turnId: string;
  speechMs: number;
  endedMsAgo: number;
} & ({ audioBase64: string; filename: string; leadMs: number } | { early: string; leadMs: number } | { text: string });

/** A turn as the socket's `turn` frame says it (docs/LIVE_TALK.md). */
function turnFrame(turn: LiveTalkTurnUpload): Record<string, unknown> {
  return {
    type: "turn",
    turn_id: turn.turnId,
    ...("text" in turn ? { text: turn.text } : { lead_ms: Math.max(0, Math.round(turn.leadMs)) }),
    ...("early" in turn ? { early: turn.early } : {}),
    ...("audioBase64" in turn ? { audio_base64: turn.audioBase64, filename: turn.filename } : {}),
    speech_ms: Math.round(turn.speechMs),
    ended_ms_ago: Math.max(0, Math.round(turn.endedMsAgo)),
  };
}

export type LiveTalkConnection = {
  sendTurn: (turn: LiveTalkTurnUpload) => boolean;
  /** What the user said so far in an utterance, at a pause: transcribed before the turn comes. */
  sendEarly: (speech: EarlySpeech) => void;
  /**
   * Open the call's transcriber: the phone's WebRTC offer for OpenAI's answer, which the server
   * trades with the session it mints. Rejects when the server could not open one.
   */
  listen: (offerSdp: string) => Promise<string>;
  interrupt: () => void;
  heard: (turnId: string, firstAudioMs: number) => void;
  /** Hang up: the server stops any turn and closes. */
  end: () => void;
};

type ConnectOptions = {
  chatId: string;
  token: string;
  clientTimezone: string | null;
  language: string | null;
  model: string | null;
  /** Every frame after `ready`. */
  onFrame: (frame: LiveTalkFrame) => void;
  /** The socket closed without the user hanging up. */
  onDropped: () => void;
  signal?: AbortSignal;
  createSocket?: (url: string) => WebSocket;
};

/** Why a connect failed before `ready`: the server's error frame, or no answer. */
/** A call that never became ready; its `code` is the gate (`liveTalkLogic.liveTalkCodeGate`). */
export class LiveTalkConnectError extends Error {
  constructor(readonly code: string) {
    super(code);
  }
}

function sendJson(socket: WebSocket, frame: Record<string, unknown>): boolean {
  if (socket.readyState !== WS_OPEN) return false;
  try {
    socket.send(JSON.stringify(frame));
    return true;
  } catch (error) {
    reportFailure("live_talk", error);
    return false;
  }
}

/** Open the call's socket, authenticate and wait for `ready`. */
export function connectLiveTalk(options: ConnectOptions): Promise<{ connection: LiveTalkConnection; ready: LiveTalkReady }> {
  const url = withAppVersion(withRequestId(liveTalkWebSocketUrl(options.chatId), newRequestId()));
  const socket = (options.createSocket ?? ((target: string) => new WebSocket(target)))(url);
  let endedByUser = false;
  let settled = false;
  let endTimer: ReturnType<typeof setTimeout> | undefined;
  /** The server said `ready`: a close before it is the refusal's, never a dropped call. */
  let connected = false;
  /** Waits for the server's answer to the transcriber's offer (null: it could not open one). */
  let listenAnswer: ((sdp: string | null) => void) | null = null;
  const answerListen = (sdp: string | null) => {
    const answer = listenAnswer;
    listenAnswer = () => undefined;
    answer?.(sdp);
  };
  return new Promise((resolve, reject) => {
    const fail = (error: LiveTalkConnectError) => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      options.signal?.removeEventListener("abort", onAbort);
      // A closed socket's close does nothing.
      socket.close();
      reject(error);
    };
    const onAbort = () => fail(new LiveTalkConnectError("aborted"));
    const timer = setTimeout(() => fail(new LiveTalkConnectError("connect_timeout")), LIVE_TALK_CONNECT_TIMEOUT_MS);
    options.signal?.addEventListener("abort", onAbort);
    if (options.signal?.aborted) onAbort(); // hung up while the token refreshed
    const connection: LiveTalkConnection = {
      sendTurn: (turn) => sendJson(socket, turnFrame(turn)),
      sendEarly: ({ id, sampleRate, audioBase64, more, show }) =>
        void sendJson(socket, { type: "early", id, sample_rate: sampleRate, audio_base64: audioBase64, more, show }),
      listen: (offerSdp) => new Promise<string>((resolveListen, rejectListen) => {
        if (listenAnswer || !sendJson(socket, { type: "listen_offer", sdp: offerSdp })) {
          rejectListen(new Error("listen_failed"));
          return;
        }
        listenAnswer = (sdp) => (sdp ? resolveListen(sdp) : rejectListen(new Error("listen_failed")));
      }),
      interrupt: () => void sendJson(socket, { type: "interrupt" }),
      heard: (turnId, firstAudioMs) =>
        void sendJson(socket, { type: "heard", turn_id: turnId, first_audio_ms: Math.max(0, Math.round(firstAudioMs)) }),
      end: () => {
        endedByUser = true;
        sendJson(socket, { type: "end" });
        endTimer = setTimeout(() => socket.close(), LIVE_TALK_END_WAIT_MS);
      },
    };
    socket.onopen = () => {
      sendJson(socket, {
        type: "auth",
        token: options.token,
        client_timezone: options.clientTimezone,
        language: options.language,
        model: options.model,
      });
    };
    socket.onmessage = (event: { data?: unknown }) => {
      const frame = parseLiveTalkFrame(event.data);
      if (!frame) return;
      // The consent screen opens as for any refused request (`lib/api/client.ts`).
      if (frame.type === "error" && frame.code === CONSENT_REQUIRED_CODE) notifyConsentRequired();
      if (!settled) {
        if (frame.type === "ready") {
          settled = true;
          connected = true;
          clearTimeout(timer);
          options.signal?.removeEventListener("abort", onAbort);
          resolve({ connection, ready: frame });
        } else if (frame.type === "error") {
          fail(new LiveTalkConnectError(frame.code));
        }
        return;
      }
      if (frame.type === "listen_answer" || frame.type === "listen_failed") {
        answerListen(frame.type === "listen_answer" ? frame.sdp : null);
        return;
      }
      options.onFrame(frame);
      // After `end`, the server's `status` is its last frame.
      if (endedByUser && frame.type === "status") socket.close();
    };
    socket.onerror = () => fail(new LiveTalkConnectError("connect_failed"));
    socket.onclose = () => {
      clearTimeout(endTimer);
      if (!settled) {
        fail(new LiveTalkConnectError("connect_failed"));
        return;
      }
      answerListen(null);
      // A refusal before `ready` already said its own line: never "couldn't connect" over it.
      if (!endedByUser && connected) options.onDropped();
    };
  });
}
