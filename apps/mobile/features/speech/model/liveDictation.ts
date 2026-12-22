import { Platform } from "react-native";

import { speechApi, speechLanguageHint, type DictationSessionCredential } from "@/features/speech/api";
import {
  applyTranscriptEvent,
  EMPTY_TRANSCRIPT,
  isEmptyCommitError,
  transcriptComplete,
  transcriptSettled,
  transcriptText,
  type DictationTranscript,
} from "@/features/speech/model/dictationTranscript";
import {
  closeRealtimeMicrophone,
  createRealtimePeer,
  debugRealtime,
  loadWebRtc,
  openRealtimeMicrophone,
  webRtcMicConstraints,
} from "@/features/speech/model/realtimePeer";
import { abortError, untilAborted } from "@/lib/api/deadline";
import { isPhysicalDevice } from "@/lib/expoRuntime";
import { startMicMeter } from "@/features/speech/model/micMeter";
import { meteringLevel } from "@/lib/speech/voiceAudio";
import { sleep } from "@/lib/scheduleTimeout";

/**
 * Live dictation: the composer mic streams to an OpenAI transcription session over WebRTC,
 * and the words come back on the call's data channel while the user
 * speaks. Recall's API mints the session (one of the day's voice inputs) and opens the call
 * with a secret it keeps (`POST /speech/dictation/session`, `/connect`); no OpenAI key or
 * secret reaches the phone. The stop commits the last words and waits for their final text,
 * about half a second, never a re-transcription of the take.
 *
 * The call starts with its mic muted: the composer has been recording since the tap, and the
 * take (`liveTake.ts`) hands the mic over (`unmute`) once the call is up, so nothing said
 * while it connected is lost and nothing is heard twice.
 *
 * WebRTC needs a dev build: in Expo Go `isLiveDictationAvailable` is false and the composer
 * records a clip and uploads it, as before.
 */

/** `heard`: a stretch of speech reached the call (an item came: words, or a stretch that failed). */
export type DictationText = { text: string; complete: boolean; heard?: boolean };

export type LiveDictation = {
  /** The minted take: its recorded clip is transcribed under it (`transcribeSpeech`). */
  callId: string;
  /** The take stops by then: the server hangs up soon after. */
  maxMs: number;
  /** The mic goes live on the call: until then it sends silence. */
  unmute: () => void;
  /** Resolves once the call has let the mic go (hung up and closed). */
  closed: Promise<void>;
  /**
   * Stop: commit the last words, wait for their final text, hang up. The whole text, and
   * whether all of it is the server's final text (`complete`); a stretch that failed, or
   * whose final text missed the wait, leaves words that may be missing.
   */
  finish: () => Promise<DictationText>;
  /** Drop the take and hang up, finishing or not; nothing lands in the draft. */
  cancel: () => void;
};

type Handlers = {
  /** The server minted the take: its id, before the call is up. */
  onMinted: (callId: string) => void;
  /**
   * The tap's recording heard speech and is sent under this take (`transcribeSpeech`): the
   * take then keeps its voice input however it ends, and the clip takes it (one charge).
   * Asked as the take ends: otherwise a take whose call heard nothing gives it back.
   */
  recordingHeard: () => boolean;
  /** The mic's level for the waveform, 0 to 1. */
  onLevel: (level: number) => void;
  /** The call failed mid-take; `text` is what was heard, and the take is over. */
  onDropped: (error: Error, text: string) => void;
};

type Peer = ReturnType<typeof createRealtimePeer>;

/** One take's call as its events arrive: the words, and whether the stop's commit has landed. */
type Call = {
  transcript: DictationTranscript;
  connected: boolean;
  closed: boolean;
  commitSent: boolean;
  commitSeen: boolean;
  /** Set while the stop waits for the final text. */
  settle: (() => void) | null;
  drop: (error: Error) => void;
};

// The stop lets audio already on its way arrive before the commit closes the take.
const STOP_TAIL_MS = 200;
// The final text comes about 0.5 s after the commit (measured 2026-11-23); past this the
// words already shown are the take.
const FINAL_WAIT_MS = 2_500;
const LEVEL_POLL_MS = 100;
// The peer closes once the server has hung the call up, or after this at the latest.
const PEER_CLOSE_GRACE_MS = 1_500;

// The composer's recording from the tap runs on until the take hands the mic over itself.
const KEEP_RECORDER = { keepRecorder: true };

/**
 * WebRTC is in this build, and not on the iOS Simulator: the take records from the tap with
 * expo-audio while the call opens, and on the Simulator expo-audio's session beside
 * VoiceProcessing IO stalled CoreAudio and aborted the app. There the clip is recorded and
 * uploaded, as in Expo Go.
 */
export function isLiveDictationAvailable(): boolean {
  // As `webRtcMicConstraints` reads it: a build without ExpoDevice counts as the Simulator.
  if (Platform.OS === "ios" && isPhysicalDevice() !== true) return false;
  return loadWebRtc() !== null;
}

function logEndFailure(error: unknown): void {
  debugRealtime("dictation-end-failed", error instanceof Error ? error.name : typeof error);
}

/** The call's `audioLevel` (linear, 0 to 1) on the waveform's scale. */
function dictationMeterLevel(audioLevel: number): number {
  if (!(audioLevel > 0)) return meteringLevel(undefined);
  return meteringLevel(20 * Math.log10(Math.min(1, audioLevel)), "peak");
}

/** A data-channel event: the words grow, and the stop's wait ends once its text is final. */
function onCallEvent(call: Call, event: Record<string, unknown>): void {
  if (call.closed) return;
  // Nothing left to commit is still the stop's answer, but a stretch a server-VAD commit
  // closed just before it may still be on its way: settle once every stretch is final.
  if (call.commitSent && (event.type === "input_audio_buffer.committed" || isEmptyCommitError(event))) {
    call.commitSeen = true;
  }
  call.transcript = applyTranscriptEvent(call.transcript, event);
  if (call.commitSeen && transcriptSettled(call.transcript)) call.settle?.();
}

/** Mint the session while the offer is made, and connect; a failure gives the voice input back. */
async function connectCall(
  token: string,
  peer: Peer,
  signal: AbortSignal,
  handlers: Pick<Handlers, "onMinted" | "recordingHeard">,
): Promise<DictationSessionCredential> {
  const credential = speechApi.createDictationSession(token, { language: speechLanguageHint() });
  credential.then(({ call_id: callId }) => handlers.onMinted(callId), logEndFailure);
  try {
    return await untilAborted(
      (async () => {
        const offerSdp = await peer.createOffer();
        if (signal.aborted) throw abortError();
        const minted = await credential;
        if (signal.aborted) throw abortError();
        await peer.connect(token, minted.call_id, offerSdp, signal, speechApi.connectDictationSession);
        return minted;
      })(),
      signal,
    );
  } catch (error) {
    peer.closeChannel();
    peer.close();
    void credential
      .then(({ call_id: callId }) => speechApi.endDictationSession(token, callId, handlers.recordingHeard()))
      .catch(logEndFailure);
    throw error;
  }
}

/** Commit the last words and wait for their final text (or nothing left to commit). */
async function commitAndWait(call: Call, peer: Peer): Promise<void> {
  if (call.closed) return;
  call.commitSent = true;
  peer.send({ type: "input_audio_buffer.commit" });
  await new Promise<void>((resolve) => {
    const deadline = setTimeout(resolve, FINAL_WAIT_MS);
    call.settle = () => {
      clearTimeout(deadline);
      resolve();
    };
  });
}

/**
 * Open the mic and the call. Rejects when it cannot: a refusal from the server keeps its code
 * (the plan, the day's cap), anything else means the call could not be made, and the caller
 * records the clip instead. `signal` cancels a start still connecting.
 */
export async function startLiveDictation(options: {
  token: string;
  signal: AbortSignal;
  handlers: Handlers;
}): Promise<LiveDictation> {
  const { token, signal, handlers } = options;
  const webrtc = loadWebRtc();
  if (!webrtc) throw new Error("webrtc_unavailable");
  const { stream, audioTracks } = await openRealtimeMicrophone(webrtc, webRtcMicConstraints(), KEEP_RECORDER);
  // Silent until the take hands the mic over: the recording holds everything said till then.
  for (const track of audioTracks) track.enabled = false;
  if (signal.aborted) {
    closeRealtimeMicrophone(stream);
    throw abortError();
  }
  const call: Call = {
    transcript: EMPTY_TRANSCRIPT,
    connected: false,
    closed: false,
    commitSent: false,
    commitSeen: false,
    settle: null,
    drop: () => undefined,
  };
  const peer = createRealtimePeer(webrtc, stream, {
    onOpen: () => undefined,
    onMessage: (event) => onCallEvent(call, event),
    onPeerFailed: (message) => call.drop(new Error(message)),
    onChannelFailed: (message) => call.drop(new Error(message)),
  });
  let session: DictationSessionCredential;
  try {
    session = await connectCall(token, peer, signal, handlers);
  } catch (error) {
    call.closed = true;
    throw error;
  }
  call.connected = true;

  const meter = startMicMeter(LEVEL_POLL_MS, () => peer.micLevel(), () => (level) => {
    if (level != null && !call.closed) handlers.onLevel(dictationMeterLevel(level));
  });
  let markClosed: () => void = () => undefined;
  const closed = new Promise<void>((resolve) => {
    markClosed = resolve;
  });
  const hangUp = () => {
    if (call.closed) return;
    call.closed = true;
    // A cancel while the stop waits for the last words ends that wait too.
    call.settle?.();
    clearInterval(meter);
    for (const track of audioTracks) track.enabled = false;
    // The server hangs up before the peer closes: OpenAI confirms a call still connected at
    // once, but one whose phone has left only after about five seconds.
    let peerOpen = true;
    const closePeer = () => {
      if (!peerOpen) return;
      peerOpen = false;
      clearTimeout(grace);
      peer.closeChannel();
      peer.close();
      markClosed();
    };
    const grace = setTimeout(closePeer, PEER_CLOSE_GRACE_MS);
    const heard = transcriptText(call.transcript).length > 0 || handlers.recordingHeard();
    void speechApi
      .endDictationSession(token, session.call_id, heard)
      .catch(logEndFailure)
      .finally(closePeer);
  };
  let finishing: Promise<DictationText> | null = null;
  call.drop = (error) => {
    if (!call.connected || call.closed || finishing) return;
    hangUp();
    handlers.onDropped(error, transcriptText(call.transcript));
  };
  const finish = async (): Promise<DictationText> => {
    await sleep(STOP_TAIL_MS);
    // The commit closes the take: nothing said after the stop goes with it.
    for (const track of audioTracks) track.enabled = false;
    await commitAndWait(call, peer);
    hangUp();
    // Complete only once the server answered the stop: a stretch still being spoken when it
    // stopped has no item yet, so the items alone cannot say nothing is missing.
    const complete = call.commitSeen && transcriptComplete(call.transcript);
    return { text: transcriptText(call.transcript), complete, heard: call.transcript.segments.length > 0 };
  };
  return {
    callId: session.call_id,
    maxMs: Math.max(1, session.max_duration_seconds) * 1000,
    unmute: () => {
      if (call.closed || finishing) return;
      for (const track of audioTracks) track.enabled = true;
    },
    closed,
    finish: () => (finishing ??= finish()),
    cancel: hangUp,
  };
}
