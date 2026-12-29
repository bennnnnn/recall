/**
 * A live talk call as one pure reducer: what the call is doing (listening, thinking, speaking),
 * which turn is in flight, and the commands each event asks for (record, send, play, stop,
 * show in the thread, hang up). `liveTalkCall.ts` holds it and runs the commands; tests drive it
 * with events alone.
 *
 * A turn is the user's utterance and the reply to it. The phone ends the utterance (the ear's
 * quiet, or a tap), sends it, and the server answers with the transcript, the reply's voice a
 * sentence at a time, and `turn_end` with the saved rows. A tap while Raylem speaks or thinks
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
};

export type LiveCallEvent =
  | { type: "ready" }
  /** The ear heard the utterance end (`endedAt`: when the user stopped). */
  | { type: "speech_ended"; endedAt: number; speechMs: number }
  /** The ear heard nothing worth sending: it listens again. */
  | { type: "no_speech" }
  | { type: "frame"; frame: LiveTalkFrame }
  | { type: "clip_started"; turnId: string; first: boolean; at: number }
  | { type: "drained"; turnId: string }
  | { type: "tap" }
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
  /** The user tapped to say they are done: the ear ends the utterance now. */
  | { type: "end_utterance" }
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
};

/** A call about to connect; `callKey` is unique to it (its start time will do). */
export function liveCallStart(callKey: string): LiveCallState {
  return { ...LIVE_CALL_START, callKey };
}

/** The face's phase: listening is "recording", a call still connecting is "thinking". */
export function liveCallFacePhase(state: LiveCallState): LiveTalkPhase {
  if (state.phase === "listening") return "recording";
  if (state.phase === "speaking") return "speaking";
  if (state.phase === "closed") return "idle";
  return "thinking";
}

/** Listening again, a fresh recording unless the mic is muted. */
function listening(state: LiveCallState, commands: LiveCallCommand[] = []): LiveCallStep {
  const next: LiveCallState = { ...state, phase: "listening", turnId: null, speechEndedAt: null, replyText: "" };
  return { state: next, commands: state.muted ? commands : [...commands, { type: "listen", mode: "listening" }] };
}

function closed(state: LiveCallState, gate: LiveTalkGate | null): LiveCallStep {
  return {
    state: { ...state, phase: "closed", turnId: null },
    commands: [{ type: "stop_playback" }, { type: "stop_listening" }, { type: "close", gate }],
  };
}

function onSpeechEnded(state: LiveCallState, endedAt: number, speechMs: number): LiveCallStep {
  if (state.phase !== "listening") return { state, commands: [] };
  const sent = state.sent + 1;
  const turnId = `${state.callKey}-${sent}`;
  return {
    state: { ...state, phase: "thinking", turnId, sent, speechEndedAt: endedAt, heardSent: false, turnEnded: false, replyText: "" },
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
    state: { ...state, turnEnded: true, timeUp },
    commands: [thread, { type: "finish_playback", turnId: frame.turn_id }, ...said],
  };
}

function onFrame(state: LiveCallState, frame: LiveTalkFrame): LiveCallStep {
  switch (frame.type) {
    case "transcript":
      return { state, commands: [{ type: "thread", turnId: frame.turn_id, event: { type: "user", text: frame.text } }] };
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

function onTap(state: LiveCallState): LiveCallStep {
  if (state.phase === "listening") return { state, commands: state.muted ? [] : [{ type: "end_utterance" }] };
  if (state.phase === "thinking" || state.phase === "speaking") {
    // The reply stops here; the turn's rows still come with its `turn_end`, unless the tap
    // came while its clip was still being read: no turn was sent, so none come.
    return listening(state, [{ type: "stop_playback" }, { type: "stop_listening" }, { type: "interrupt" }]);
  }
  return { state, commands: [] };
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
    case "speech_ended":
      return onSpeechEnded(state, event.endedAt, event.speechMs);
    case "no_speech":
      return state.phase === "listening" && !state.muted
        ? { state, commands: [{ type: "listen", mode: "listening" }] }
        : { state, commands: [] };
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
    case "tap":
      return onTap(state);
    case "barge_in":
      if (state.phase !== "speaking") return { state, commands: [] };
      return {
        state: { ...state, phase: "listening", turnId: null, speechEndedAt: null, replyText: "" },
        commands: [{ type: "stop_playback" }, { type: "interrupt" }, { type: "keep_listening" }],
      };
    case "mute":
      if (event.muted === state.muted) return { state, commands: [] };
      if (state.phase !== "listening" && state.phase !== "speaking") return { state: { ...state, muted: event.muted }, commands: [] };
      if (event.muted) return { state: { ...state, muted: true }, commands: [{ type: "stop_listening" }] };
      return {
        state: { ...state, muted: false },
        commands: [{ type: "listen", mode: state.phase === "speaking" ? "over_playback" : "listening" }],
      };
    case "dropped":
      return closed(state, "connect_failed");
    case "hang_up":
      return closed(state, null);
  }
}
