import { speechApi } from "@/features/speech/api";
import { startCallAudio } from "@/features/speech/model/callAudio";
import { keepLeaseRenewed } from "@/features/speech/model/liveTalkLease";
import { createRealtimeMicGate } from "@/features/speech/model/realtimeMicGate";
import {
  closeRealtimeMicrophone,
  createRealtimePeer,
  debugRealtime,
  loadWebRtc,
  openRealtimeMicrophone,
  webRtcMicConstraints,
} from "@/features/speech/model/realtimePeer";
import { runRealtimeFunctionCall } from "@/features/speech/model/realtimeTools";
import {
  initialRealtimeTurnState,
  reduceRealtimeTurn,
  type RealtimeTurnCommand,
  type RealtimeTurnEvent,
  type RealtimeVoiceEvent,
} from "@/features/speech/model/realtimeTurnState";
import { abortError, untilAborted } from "@/lib/api/deadline";

export type { RealtimeVoiceEvent };

export type RealtimeVoiceSession = {
  callId: string | null;
  /** The longest the call may run (its cap, or the month's minutes left); hang up by then. */
  maxDurationSeconds: number | null;
  setMuted: (muted: boolean) => void;
  cancelResponse: () => void;
  close: () => void;
};

const TOOL_LIMIT_RESULT = {
  content: "Voice lookup limit reached. Answer from available context and disclose missing facts.",
};

export function isRealtimeVoiceAvailable(): boolean {
  return loadWebRtc() !== null;
}

/** Each lookup answers the model; a full set from the current turn asks it to go on. */
function runToolCalls(
  { epoch, turnId, calls }: Extract<RealtimeTurnCommand, { type: "run_tools" }>,
  context: { token: string; chatId?: string | null; callId: string | null },
  dispatch: (event: RealtimeTurnEvent) => void,
): void {
  const { token, chatId, callId } = context;
  void Promise.all(calls.map(async ({ call, withinLimit }) => {
    const result = withinLimit && callId && chatId
      ? await runRealtimeFunctionCall(call, { token, chatId, callId, turnId })
      : TOOL_LIMIT_RESULT;
    dispatch({ type: "tool_output", epoch, callId: call.call_id, result });
  })).then(() => dispatch({ type: "tools_settled", epoch }));
}

/**
 * The server reserved this month's minutes when it minted the call; a call
 * that never connected gives them back (it is charged only the seconds since
 * the mint). The mint may still be in flight when the offer fails, so wait for
 * it: a call id that arrives after the failure is ended too.
 */
function releaseMintedSession(
  token: string,
  credential: ReturnType<typeof speechApi.createRealtimeSession>,
): void {
  void credential
    .then(({ call_id: callId }) => (callId ? speechApi.endRealtimeSession(token, callId) : undefined))
    .catch(() => {});
}

/**
 * The server holds one short lease of the minutes: renewed while the call runs, and a refusal
 * ends the call in its own words (the same fatal error as a dropped connection).
 */
function renewLeaseWhileRunning(
  options: { token: string; onEvent: (event: RealtimeVoiceEvent) => void },
  callId: string | null,
): () => void {
  return keepLeaseRenewed(
    () => (callId ? speechApi.renewRealtimeSession(options.token, callId) : Promise.resolve()),
    (gate) => options.onEvent({ type: "error", message: "live_talk_lease_refused", fatal: true, gate }),
  );
}

type NativeWebRtc = NonNullable<ReturnType<typeof loadWebRtc>>;
type CallAudio = Awaited<ReturnType<typeof startCallAudio>>;
type MicStream = Parameters<typeof createRealtimePeer>[1];

/**
 * The call's route and microphone, or neither. The route comes first, so WebRTC's audio starts
 * on it; a mic that fails, or a hang-up while it opens, gives both back. A phone call or
 * another app that takes the audio while the route is held is said as `interrupted`.
 */
async function openCallMedia(
  webrtc: NativeWebRtc,
  mic: ReturnType<typeof webRtcMicConstraints>,
  hangUp: AbortSignal,
  onEvent: (event: RealtimeVoiceEvent) => void,
) {
  const callAudio = await startCallAudio(() => onEvent({ type: "interrupted" }));
  try {
    if (hangUp.aborted) throw abortError();
    const media = await openRealtimeMicrophone(webrtc, mic);
    if (hangUp.aborted) {
      closeRealtimeMicrophone(media.stream);
      throw abortError();
    }
    return { callAudio, ...media };
  } catch (error) {
    callAudio.stop();
    throw error;
  }
}

/** The call's peer, reporting to its turn; one that cannot be built gives the route back (it frees the mic). */
function createCallPeer(webrtc: NativeWebRtc, stream: MicStream, callAudio: CallAudio, dispatch: (event: RealtimeTurnEvent) => void) {
  try {
    return createRealtimePeer(webrtc, stream, {
      onOpen: () => dispatch({ type: "channel_open" }),
      onMessage: (event) => dispatch({ type: "server_event", event, receivedAt: Date.now() }),
      onPeerFailed: (message) => dispatch({ type: "peer_failed", message }),
      onChannelFailed: (message) => dispatch({ type: "channel_failed", message }),
    });
  } catch (error) {
    callAudio.stop();
    throw error;
  }
}

export async function createRealtimeVoiceSession(options: {
  token: string;
  chatId?: string | null;
  onEvent: (event: RealtimeVoiceEvent) => void;
  /** Aborts on a hang-up while the call connects: its route, mic and minutes go back at once. */
  signal?: AbortSignal;
}): Promise<RealtimeVoiceSession> {
  const webrtc = loadWebRtc();
  if (!webrtc) {
    throw new Error("webrtc_unavailable");
  }
  const hangUp = options.signal ?? new AbortController().signal;
  const mic = webRtcMicConstraints();
  const { callAudio, stream, audioTracks } = await openCallMedia(webrtc, mic, hangUp, options.onEvent);

  let callId: string | null = null;
  let maxDurationSeconds: number | null = null;
  let turn = initialRealtimeTurnState(mic.echoCancellation);

  const perform = (command: RealtimeTurnCommand) => {
    switch (command.type) {
      case "send":
        return peer.send(command.payload);
      case "emit":
        return options.onEvent(command.event);
      case "set_mic":
        return gate.setMic(command.enabled);
      case "start_timer":
        return gate.start(command.timer, command.ms, command.then);
      case "clear_timer":
        return gate.clear(command.timer);
      case "run_tools":
        return runToolCalls(command, { token: options.token, chatId: options.chatId, callId }, dispatch);
      case "log":
        return debugRealtime(command.stage, command.detail);
    }
  };
  const dispatch = (event: RealtimeTurnEvent) => {
    const step = reduceRealtimeTurn(turn, event);
    turn = step.state;
    for (const command of step.commands) perform(command);
  };

  const gate = createRealtimeMicGate(audioTracks, dispatch);
  const peer = createCallPeer(webrtc, stream, callAudio, dispatch);
  let stopLease = () => {};
  const tearDown = () => {
    stopLease();
    gate.clearAll();
    peer.close();
    callAudio.stop();
  };

  // Mint the session while local ICE gathering proceeds. No OpenAI key or
  // secret reaches the app: the offer goes through Recall's API, which opens
  // the call and can hang it up. Every failure from here releases the mint.
  const credentialPromise = speechApi.createRealtimeSession(options.token, {
    chatId: options.chatId,
    bargeIn: mic.echoCancellation,
  });

  try {
    // A hang-up does not wait for the connect: the call is torn down as it happens. The work
    // below stops there too: the offer still went to Recall, which opened a call nobody was on.
    await untilAborted((async () => {
      const offerSdp = await peer.createOffer();
      if (hangUp.aborted) throw abortError();
      const credential = await credentialPromise;
      if (hangUp.aborted) throw abortError();
      callId = credential.call_id;
      maxDurationSeconds = credential.max_duration_seconds ?? null;
      debugRealtime("session-ready", {
        model: credential.model,
        expiresAt: credential.expires_at,
      });
      await peer.connect(options.token, credential.call_id, offerSdp, hangUp);
    })(), hangUp);
  } catch (error) {
    dispatch({ type: "close" });
    tearDown();
    peer.closeChannel();
    releaseMintedSession(options.token, credentialPromise);
    throw error;
  }
  stopLease = renewLeaseWhileRunning(options, callId);

  return {
    callId,
    maxDurationSeconds,
    setMuted: (muted: boolean) => dispatch({ type: "set_muted", muted }),
    cancelResponse: () => dispatch({ type: "cancel_response" }),
    close: () => {
      if (turn.closed) return;
      dispatch({ type: "close" });
      debugRealtime("closing-session");
      peer.closeChannel();
      tearDown();
    },
  };
}
