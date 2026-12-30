/**
 * A live talk call as one pure reducer: what the call is doing (listening, thinking, speaking),
 * which turn is in flight, and the commands each event asks for (record, send, play, stop,
 * show in the thread, hang up). `liveTalkCall.ts` holds it and runs the commands; tests drive it
 * with events alone.
 *
 * A turn is the user's utterance and the reply to it. While the user speaks, their words so far
 * show at each pause as the next turn's line. The phone ends the utterance at the ear's
 * quiet, sends it, and the server answers with the transcript, the reply's voice a
 * sentence at a time, and `turn_end` with the saved rows. Stop while Raylem speaks or thinks
 * interrupts: the voice stops, the server stops the reply, and the ear listens again. Where the
 * ear hears the user over Raylem's voice (`hearsOverPlayback`: the call's transcriber, not on
 * Android, `hearsOverReply`), speaking over Raylem does the same.
 */
import type { LiveTalkSpeakEvent } from "@/features/speech/model/liveTalkEvents";
import { liveTalkCodeGate, type LiveTalkGate, type LiveTalkPhase } from "@/features/speech/model/liveTalkLogic";
import type { LiveTalkFrame } from "@/features/speech/model/liveTalkSocket";

type CallPhase = "connecting" | "listening" | "thinking" | "speaking" | "closed";

export type LiveCallState = {
  phase: CallPhase;
  /** Names this call's turns apart from another call's in the same chat. */
  callKey: string;
  /** The turn whose voice plays (or will): frames of any other turn play nothing. */
  turnId: string | null;
  /** Turns sent so far, which names the next. */
  sent: number;
  /** When the user stopped speaking, for the turn in flight: "heard" is measured from it. */
  speechEndedAt: number | null;
  /** The turn's first audio was reported heard. */
  heardSent: boolean;
  /** The turn's `turn_end` is in. */
  turnEnded: boolean;
  /** The month's minutes ran out with this turn: the call ends once its voice has played. */
  timeUp: boolean;
  muted: boolean;
  /** The reply's words so far, for its bubble while it speaks. */
  replyText: string;
  /** The utterance being said, as the ear names it (`early`): only its words show. */
  saying: string | null;
  /** The user's line is shown from those words, with no transcript yet: it goes if none comes. */
  draft: boolean;
};

export type LiveCallEvent =
  | { type: "ready" }
  /** What was said by a pause went up, as the utterance `id`: its words so far may come. */
  | { type: "said_so_far"; id: string }
  /** The ear heard the utterance end (`endedAt`: when the user stopped). */
  | { type: "speech_ended"; endedAt: number; speechMs: number }
  /** The ear heard nothing worth sending: it listens again. */
  | { type: "no_speech" }
  | { type: "frame"; frame: LiveTalkFrame }
  | { type: "clip_started"; turnId: string; first: boolean; at: number }
  | { type: "drained"; turnId: string }
  /** The stop button, while Raylem thinks or speaks. */
  | { type: "stop" }
  /** Speech over Raylem's voice (an ear that `hearsOverPlayback` only). */
  | { type: "barge_in" }
  | { type: "mute"; muted: boolean }
  /** The socket closed without a hang-up. */
  | { type: "dropped" }
  | { type: "hang_up" };

export type LiveCallCommand =
  /** Start a fresh recording: `over_playback` listens past Raylem's voice for a barge-in. */
  | { type: "listen"; mode: "listening" | "over_playback" }
  /** The recording running over playback is now the user's turn. */
  | { type: "keep_listening" }
  | { type: "stop_listening" }
  | { type: "upload"; turnId: string; speechMs: number; endedAt: number }
  | { type: "interrupt" }
  | { type: "enqueue"; turnId: string; seq: number; audioBase64: string; contentType: string; levels: readonly number[] }
  | { type: "finish_playback"; turnId: string }
  | { type: "stop_playback" }
  | { type: "heard"; turnId: string; ms: number }
  | { type: "thread"; turnId: string; event: LiveTalkSpeakEvent }
  /** A turn failed and the call goes on: say so. */
  | { type: "say"; key: string }
  /** Hang up; `gate` says why (null: the user hung up, or nothing to say). */
  | { type: "close"; gate: LiveTalkGate | null };

type LiveCallStep = { state: LiveCallState; commands: LiveCallCommand[] };

const LIVE_CALL_START: LiveCallState = {
  phase: "connecting",
  callKey: "",
  turnId: null,
  sent: 0,
  speechEndedAt: null,
  heardSent: false,
  turnEnded: false,
  timeUp: false,
  muted: false,
  replyText: "",
  saying: null,
  draft: false,
};

/** A call about to connect; `callKey` is unique to it (its start time will do). */
export function liveCallStart(callKey: string): LiveCallState {
  return { ...LIVE_CALL_START, callKey };
}

/** The screen's phase: listening is "recording". */
export function liveCallFacePhase(state: LiveCallState): LiveTalkPhase {
  if (state.phase === "listening") return "recording";
  if (state.phase === "speaking") return "speaking";
  if (state.phase === "closed") return "idle";
  return state.phase;
}

/** The turn the user's words belong to: the one in flight, or the next while they speak. */
function userTurn(state: LiveCallState): string {
  return state.turnId ?? `${state.callKey}-${state.sent + 1}`;
}

/** The user's line, when only their words so far made it, goes: no turn holds them. */
function unsaid(state: LiveCallState): LiveCallCommand[] {
  return state.draft ? [{ type: "thread", turnId: userTurn(state), event: { type: "unsaid" } }] : [];
}

/** Listening again, a fresh recording unless the mic is muted. */
function listening(state: LiveCallState, commands: LiveCallCommand[] = []): LiveCallStep {
  const next: LiveCallState = {
    ...state, phase: "listening", turnId: null, speechEndedAt: null, replyText: "", saying: null, draft: false,
  };
  const before = [...unsaid(state), ...commands];
  return { state: next, commands: state.muted ? before : [...before, { type: "listen", mode: "listening" }] };
}

function closed(state: LiveCallState, gate: LiveTalkGate | null): LiveCallStep {
  return {
    state: { ...state, phase: "closed", turnId: null, saying: null, draft: false },
    commands: [...unsaid(state), { type: "stop_playback" }, { type: "stop_listening" }, { type: "close", gate }],
  };
}

function onSpeechEnded(state: LiveCallState, endedAt: number, speechMs: number): LiveCallStep {
  if (state.phase !== "listening") return { state, commands: [] };
  const sent = state.sent + 1;
  const turnId = userTurn(state);
  return {
    state: { ...state, phase: "thinking", turnId, sent, speechEndedAt: endedAt, heardSent: false, turnEnded: false, replyText: "", saying: null },
    commands: [{ type: "upload", turnId, speechMs, endedAt }],
  };
}

function onTurnEnd(state: LiveCallState, frame: Extract<LiveTalkFrame, { type: "turn_end" }>): LiveCallStep {
  const thread: LiveCallCommand = {
    type: "thread",
    turnId: frame.turn_id,
    event: { type: "done", user_message: frame.user_message, assistant_message: frame.assistant_message },
  };
  const timeUp = frame.remaining_seconds <= 0;
  if (frame.turn_id !== state.turnId) {
    // An interrupted turn's rows still land in the thread; its voice is long gone.
    return timeUp && state.phase === "listening" ? closed(state, "limit") : { state, commands: [thread] };
  }
  const said: LiveCallCommand[] = frame.voice_cut_short ? [{ type: "say", key: "chat.live_talk_voice_cut_short" }] : [];
  return {
    state: { ...state, turnEnded: true, timeUp, draft: false },
    // Its saved line takes the draft's place; a turn saved without one leaves none.
    commands: [thread, ...(frame.user_message ? [] : unsaid(state)), { type: "finish_playback", turnId: frame.turn_id }, ...said],
  };
}

function onFrame(state: LiveCallState, frame: LiveTalkFrame): LiveCallStep {
  switch (frame.type) {
    case "words": {
      if (state.phase !== "listening" || frame.id !== state.saying) return { state, commands: [] };
      const event: LiveTalkSpeakEvent = { type: "user", text: frame.text };
      return { state: { ...state, draft: true }, commands: [{ type: "thread", turnId: userTurn(state), event }] };
    }
    case "transcript":
      return { state: frame.turn_id === state.turnId ? { ...state, draft: false } : state, commands: [{ type: "thread", turnId: frame.turn_id, event: { type: "user", text: frame.text } }] };
    case "no_speech":
      return frame.turn_id === state.turnId ? listening(state) : { state, commands: [] };
    case "audio": {
      if (frame.turn_id !== state.turnId) return { state, commands: [] };
      const replyText = [state.replyText, frame.text].filter(Boolean).join(" ");
      return {
        state: { ...state, replyText },
        commands: [
          { type: "enqueue", turnId: frame.turn_id, seq: frame.seq, audioBase64: frame.audio_base64, contentType: frame.content_type, levels: frame.levels ?? [] },
          { type: "thread", turnId: frame.turn_id, event: { type: "assistant", text: replyText } },
        ],
      };
    }
    case "turn_end":
      return onTurnEnd(state, frame);
    case "error":
      // A call nobody spoke in for ten minutes ends quietly, as a hang-up does.
      if (frame.ends_call) return closed(state, frame.code === "idle" ? null : liveTalkCodeGate(frame.code));
      if (frame.turn_id && frame.turn_id === state.turnId) {
        return listening(state, [{ type: "stop_playback" }, { type: "say", key: "chat.live_talk_turn_failed" }]);
      }
      return { state, commands: [] };
    default:
      return { state, commands: [] };
  }
}

function onStop(state: LiveCallState): LiveCallStep {
  if (state.phase !== "thinking" && state.phase !== "speaking") return { state, commands: [] };
  // The reply stops here; the turn's rows still come with its `turn_end`, unless the stop
  // came while its clip was still being read: no turn was sent, so none come.
  return listening(state, [{ type: "stop_playback" }, { type: "stop_listening" }, { type: "interrupt" }]);
}

function onMute(state: LiveCallState, muted: boolean): LiveCallStep {
  if (muted === state.muted) return { state, commands: [] };
  if (state.phase !== "listening" && state.phase !== "speaking") return { state: { ...state, muted }, commands: [] };
  // Muted mid-sentence: what was said so far is dropped with its recording.
  if (muted) return { state: { ...state, muted, saying: null, draft: false }, commands: [...unsaid(state), { type: "stop_listening" }] };
  return {
    state: { ...state, muted },
    commands: [{ type: "listen", mode: state.phase === "speaking" ? "over_playback" : "listening" }],
  };
}

export function liveCallReduce(state: LiveCallState, event: LiveCallEvent): LiveCallStep {
  if (state.phase === "closed") {
    // A turn still saving at hang-up: its saved rows still take its lines' place, and its
    // user line still comes first. "ok thanks, bye", then ✕ before the transcript: the
    // saved rows had no line to replace, and both were missing until a reload (review of #3111).
    if (event.type === "frame" && event.frame.type === "transcript") {
      const { turn_id: turnId, text } = event.frame;
      return { state, commands: [{ type: "thread", turnId, event: { type: "user", text } }] };
    }
    if (event.type === "frame" && event.frame.type === "turn_end") {
      const { turn_id: turnId, user_message: user, assistant_message: assistant } = event.frame;
      return { state, commands: [{ type: "thread", turnId, event: { type: "done", user_message: user, assistant_message: assistant } }] };
    }
    return { state, commands: [] };
  }
  switch (event.type) {
    case "ready":
      return state.phase === "connecting" ? listening(state) : { state, commands: [] };
    case "said_so_far":
      return { state: state.phase === "listening" && !state.muted ? { ...state, saying: event.id } : state, commands: [] };
    case "speech_ended":
      return onSpeechEnded(state, event.endedAt, event.speechMs);
    case "no_speech":
      return state.phase === "listening" && !state.muted ? listening(state) : { state, commands: [] };
    case "frame":
      return onFrame(state, event.frame);
    case "clip_started": {
      if (event.turnId !== state.turnId) return { state, commands: [] };
      const commands: LiveCallCommand[] = [];
      if (event.first && !state.heardSent && state.speechEndedAt != null) {
        commands.push({ type: "heard", turnId: event.turnId, ms: event.at - state.speechEndedAt });
      }
      const listenOver = state.phase !== "speaking" && !state.muted;
      if (listenOver) commands.push({ type: "listen", mode: "over_playback" });
      return { state: { ...state, phase: "speaking", heardSent: true }, commands };
    }
    case "drained":
      if (event.turnId !== state.turnId || !state.turnEnded) return { state, commands: [] };
      if (state.timeUp) return closed(state, "limit");
      return listening(state, [{ type: "stop_listening" }]);
    case "stop":
      return onStop(state);
    case "barge_in":
      if (state.phase !== "speaking") return { state, commands: [] };
      return {
        state: { ...state, phase: "listening", turnId: null, speechEndedAt: null, replyText: "" },
        commands: [{ type: "stop_playback" }, { type: "interrupt" }, { type: "keep_listening" }],
      };
    case "mute":
      return onMute(state, event.muted);
    case "dropped":
      return closed(state, "connect_failed");
    case "hang_up":
      return closed(state, null);
  }
}
