/**
 * One live talk call: the socket (`liveTalkSocket.ts`), the ear, the reply's voice
 * (`livePlayback.ts`) and the reducer that decides between them (`liveTalkTurnState.ts`). The
 * ear is the call's transcriber (`liveListenEar.ts`: the words written as the user speaks) where
 * it opens, else the streaming ear (`liveStreamEar.ts`: what was said goes up at each pause),
 * else the recorded-clip ear (`liveEar.ts`), which takes over from either when it fails.
 * Each event goes through the reducer, and this runs the commands it returns. The hook
 * (`useLiveTalk`) starts a call, shows its face and hangs it up.
 */
import { isLiveDictationAvailable } from "@/features/speech/model/liveDictation";
import { createLiveEar, type EarHandlers, type LiveEar, type Utterance } from "@/features/speech/model/liveEar";
import { createStreamEar } from "@/features/speech/model/liveStreamEar";
import { openListenEar } from "@/features/speech/model/liveListenEar";
import type { LiveTalkSpeakEvent } from "@/features/speech/model/liveTalkEvents";
import type { LiveTalkGate, LiveTalkPhase } from "@/features/speech/model/liveTalkLogic";
import { createLivePlayback, type LivePlayback } from "@/features/speech/model/livePlayback";
import {
  connectLiveTalk,
  LiveTalkConnectError,
  type LiveTalkConnection,
  type LiveTalkFrame,
} from "@/features/speech/model/liveTalkSocket";
import {
  liveCallFacePhase,
  liveCallReduce,
  liveCallStart,
  type LiveCallCommand,
  type LiveCallEvent,
  type LiveCallState,
} from "@/features/speech/model/liveTalkTurnState";
import { freshAccessToken } from "@/lib/api/client";
import { reportFailure } from "@/lib/sentry";
import { deleteVoiceRecording, readRecordingBase64 } from "@/lib/speech/voiceAudio";

export type LiveCallView = { phase: LiveTalkPhase; voicePlaying: boolean };

type CallOptions = {
  chatId: string;
  token: string;
  language: string | null;
  model: string | null;
  clientTimezone: string | null;
  signal?: AbortSignal;
  /** Whether the user muted while the call connected: it starts muted then. */
  mutedAtStart?: () => boolean;
  /** Whether the chat shows now: the user's words are then written while they speak. */
  wordsShown?: () => boolean;
  onView: (view: LiveCallView) => void;
  onThread: (turnId: string, event: LiveTalkSpeakEvent) => void;
  onSay: (key: string) => void;
  /** The call is over; `gate` says why when it was not the user's hang-up. */
  onClosed: (gate: LiveTalkGate | null) => void;
};

export type LiveTalkCall = {
  /** Raylem stops thinking or speaking, and listens. */
  stop: () => void;
  setMuted: (muted: boolean) => void;
  hangUp: () => void;
};

/** Each call's timings in a development build: a release logs nothing per turn. */
function logTiming(stage: string, detail: Record<string, string | number>): void {
  if (typeof __DEV__ !== "undefined" && __DEV__) console.info("[live-talk]", stage, detail);
}

type Parts = { ear: LiveEar; playback: LivePlayback; connection: LiveTalkConnection | null };

/** The utterance waiting to be sent: the ear's clip or words, until its turn's upload takes it. */
type Pending = { utterance: Utterance | null };

/** The transcriber's session opens within this, or the call starts without it. */
const LISTEN_OPEN_TIMEOUT_MS = 6_000;

/**
 * Runs a command; the ear's are queued one after another (a stop before the next listen).
 * `turnOpen` says whether a turn is still the call's own: a stop or a hang-up while its clip
 * was read sends nothing.
 */
function runner(
  parts: Parts,
  options: CallOptions,
  pending: Pending,
  dispatch: (event: LiveCallEvent) => void,
  turnOpen: (turnId: string) => boolean,
) {
  let earWork: Promise<void> = Promise.resolve();
  const onEar = (work: () => Promise<void> | void) => {
    earWork = earWork.then(work).catch((error: unknown) => reportFailure("live_talk", error));
  };
  const upload = async (command: Extract<LiveCallCommand, { type: "upload" }>) => {
    const utterance = pending.utterance;
    pending.utterance = null;
    const turn = { turnId: command.turnId, speechMs: command.speechMs };
    let sent = false;
    if (utterance && !("file" in utterance)) {
      sent = Boolean(parts.connection?.sendTurn({ ...turn, ...utterance, endedMsAgo: Date.now() - command.endedAt }));
    } else if (utterance) {
      const audioBase64 = await readRecordingBase64(utterance.file);
      await deleteVoiceRecording(utterance.file);
      // Interrupted or hung up while the clip was read: the turn is over, nothing to say.
      if (!turnOpen(command.turnId)) return;
      sent = audioBase64 != null && Boolean(parts.connection?.sendTurn({
        ...turn,
        audioBase64,
        filename: utterance.file.split("/").pop() ?? "turn.m4a",
        leadMs: utterance.leadMs,
        endedMsAgo: Date.now() - command.endedAt,
      }));
    }
    logTiming("sent", {
      turn: command.turnId,
      stt: !utterance || "file" in utterance ? "clip" : "text" in utterance ? "live" : "early",
      speech_ms: command.speechMs,
      ended_ms_ago: Date.now() - command.endedAt,
    });
    if (!sent) dispatch({ type: "frame", frame: { type: "no_speech", turn_id: command.turnId } });
  };
  return (command: LiveCallCommand) => {
    switch (command.type) {
      case "listen":
        if (command.mode === "over_playback" && !parts.ear.hearsOverPlayback) return;
        onEar(() => parts.ear.listen(command.mode));
        return;
      case "keep_listening":
        parts.ear.keep();
        return;
      case "stop_listening":
        onEar(() => parts.ear.stop());
        return;
      case "upload":
        void upload(command);
        return;
      case "interrupt":
        parts.connection?.interrupt();
        return;
      case "enqueue":
        parts.playback.enqueue(command.turnId, command.seq, command.audioBase64, command.contentType, command.levels);
        return;
      case "finish_playback":
        parts.playback.finishTurn(command.turnId);
        return;
      case "stop_playback":
        parts.playback.stop();
        return;
      case "heard":
        logTiming("heard", { turn: command.turnId, first_audio_ms: command.ms });
        parts.connection?.heard(command.turnId, command.ms);
        return;
      case "thread":
        options.onThread(command.turnId, command.event);
        return;
      case "say":
        options.onSay(command.key);
        return;
      case "close":
        onEar(() => parts.ear.close());
        parts.connection?.end();
        options.onClosed(command.gate);
        return;
    }
  };
}

/**
 * The call's transcriber, or null where it cannot open (no WebRTC, the iOS Simulator, the server
 * refused, too slow): the call keeps the ear it has.
 */
async function openTranscriber(
  connection: LiveTalkConnection,
  handlers: EarHandlers,
  onFailed: () => void,
): Promise<LiveEar | null> {
  if (!isLiveDictationAvailable()) return null;
  let timer: ReturnType<typeof setTimeout> | undefined;
  const opening = openListenEar({
    exchange: (offerSdp) => connection.listen(offerSdp),
    handlers: { ...handlers, onFailed: (error) => {
      reportFailure("live_talk", error);
      onFailed();
    } },
  });
  const late = new Promise<null>((resolve) => {
    timer = setTimeout(() => resolve(null), LISTEN_OPEN_TIMEOUT_MS);
  });
  try {
    const ear = await Promise.race([opening, late]);
    // Opened after the wait: let its mic go.
    if (!ear) {
      void opening.then(
        (opened) => opened.close(),
        (error: unknown) => logTiming("listen_failed", { reason: error instanceof Error ? error.message : "unknown" }),
      );
    }
    return ear;
  } catch (error) {
    logTiming("listen_failed", { reason: error instanceof Error ? error.message : "unknown" });
    return null;
  } finally {
    clearTimeout(timer);
  }
}

/** Connect and start listening; rejects (`LiveTalkConnectError`) when the call cannot start. */
export async function startLiveTalkCall(options: CallOptions): Promise<LiveTalkCall> {
  let state: LiveCallState = liveCallStart(String(Date.now()));
  let voicePlaying = false;
  const pending: Pending = { utterance: null };
  const view = () => options.onView({ phase: liveCallFacePhase(state), voicePlaying });
  // Bound below: the parts call back into the dispatch that runs their commands.
  let run: (command: LiveCallCommand) => void = () => undefined;
  const dispatch = (event: LiveCallEvent) => {
    const step = liveCallReduce(state, event);
    const changed = step.state !== state;
    state = step.state;
    if (changed) view();
    step.commands.forEach((command) => run(command));
  };
  const earHandlers: EarHandlers = {
    onUtterance: (utterance, endedAt, speechMs) => {
      pending.utterance = utterance;
      dispatch({ type: "speech_ended", endedAt, speechMs });
      // Not taken (the call moved on meanwhile): the clip goes.
      if (pending.utterance === utterance) {
        pending.utterance = null;
        if ("file" in utterance) void deleteVoiceRecording(utterance.file);
      }
    },
    onNoSpeech: () => dispatch({ type: "no_speech" }),
    onBargeIn: () => dispatch({ type: "barge_in" }),
    onError: () => dispatch({ type: "frame", frame: { type: "error", code: "mic_unavailable", ends_call: true } }),
  };
  /** The ear in use failed: the recorded clip takes over, listening if the call was. */
  const clipEar = () => {
    parts.ear = createLiveEar(earHandlers);
    dispatch({ type: "no_speech" });
  };
  const parts: Parts = {
    ear: createStreamEar({
      ...earHandlers,
      wordsShown: options.wordsShown,
      onPause: (speech) => {
        parts.connection?.sendEarly(speech);
        dispatch({ type: "said_so_far", id: speech.id });
      },
      onFailed: (error) => {
        reportFailure("live_talk", error);
        clipEar();
      },
    }),
    playback: createLivePlayback({
      onClipStarted: (turnId, first) => dispatch({ type: "clip_started", turnId, first, at: Date.now() }),
      onPlayingChange: (playing) => {
        voicePlaying = playing;
        view();
      },
      onDrained: (turnId) => dispatch({ type: "drained", turnId }),
    }),
    connection: null,
  };
  run = runner(parts, options, pending, dispatch, (turnId) => state.phase !== "closed" && state.turnId === turnId);
  // An hour-old token is refreshed first, as the chat socket's is (NET-12): sent as it was, the
  // server refused the call with "unauthorized" and the phone said it couldn't connect.
  const token = (await freshAccessToken(options.token)) ?? options.token;
  const { connection, ready } = await connectLiveTalk({
    chatId: options.chatId,
    token,
    clientTimezone: options.clientTimezone,
    language: options.language,
    model: options.model,
    signal: options.signal,
    onFrame: (frame: LiveTalkFrame) => dispatch({ type: "frame", frame }),
    onDropped: () => dispatch({ type: "dropped" }),
  });
  parts.connection = connection;
  // A server that streams no call to a transcriber: the ear it has, no WebRTC mic opened.
  const listenEar = ready.live_listen === false ? null : await openTranscriber(connection, earHandlers, clipEar);
  if (options.signal?.aborted) {
    // Hung up while the transcriber opened: no "ready", so the mic never opens after the end
    // chime; the hook hears the abort as any connect's.
    void listenEar?.close();
    connection.end();
    throw new LiveTalkConnectError("aborted");
  }
  if (state.phase === "closed") {
    // The call ended while the transcriber opened (the socket dropped): let its mic go.
    void listenEar?.close();
  } else if (listenEar) {
    parts.ear = listenEar;
  }
  if (options.mutedAtStart?.()) dispatch({ type: "mute", muted: true });
  dispatch({ type: "ready" });
  return {
    stop: () => dispatch({ type: "stop" }),
    setMuted: (muted) => dispatch({ type: "mute", muted }),
    hangUp: () => dispatch({ type: "hang_up" }),
  };
}
