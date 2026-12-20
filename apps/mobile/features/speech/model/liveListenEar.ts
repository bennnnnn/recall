/**
 * Live talk's ear while the call's transcriber is open (owner, 2026-12-17): the mic streams over
 * WebRTC, through the phone's echo canceller, to one OpenAI transcription session for the whole
 * call (the server's `speech.live_listen` opens it and keeps its secret), and the words come back
 * on the call's data channel while the user speaks. The VAD (`liveVad.ts`) reads the call's mic
 * level; when the user stops, the ear commits the turn's audio and waits for its final text,
 * about half a second, and hands up that text in place of a clip. gpt-live-transcribe takes no
 * server VAD: the phone's commit ends each turn.
 *
 * On iOS the call's voice-processing mic lets the user be heard over Raylem's own voice, so
 * speaking over a reply interrupts it; on Android it does not listen while Raylem speaks
 * (`hearsOverReply`), and a tap interrupts. A session that fails mid-call says so (`onFailed`)
 * and the call goes on with the recorded-clip ear (`liveEar.ts`); Expo Go, which has no WebRTC,
 * only ever has that one.
 */
import { Platform } from "react-native";

import {
  applyTranscriptEvent,
  EMPTY_TRANSCRIPT,
  isEmptyCommitError,
  transcriptSettled,
  transcriptText,
  type DictationTranscript,
} from "@/features/speech/model/dictationTranscript";
import type { EarHandlers, LiveEar } from "@/features/speech/model/liveEar";
import {
  hearsOverReply,
  LISTENING,
  OVER_PLAYBACK,
  onEarLevel,
  startVad,
  vadTap,
  type VadOutcome,
  type VadSettings,
  type VadState,
} from "@/features/speech/model/liveVad";
import {
  createRealtimePeer,
  loadWebRtc,
  openRealtimeMicrophone,
  webRtcMicConstraints,
} from "@/features/speech/model/realtimePeer";
import { startMicMeter } from "@/features/speech/model/micMeter";
import { meteringLevel } from "@/lib/speech/voiceAudio";
import { sleep } from "@/lib/scheduleTimeout";

/** How often the call's mic level is read for the VAD. */
const LEVEL_POLL_MS = 100;
/** Audio already on its way arrives before the commit closes the turn. */
const STOP_TAIL_MS = 150;
/** The final text comes about 0.5 s after the commit; past this the words heard are the turn. */
const FINAL_WAIT_MS = 2_500;

type ListenHandlers = EarHandlers & {
  /** The session failed mid-call: the call goes on with the clip ear. */
  onFailed: (error: Error) => void;
};

type Take = { vad: VadState; settings: VadSettings; done: boolean };

/** The call's `audioLevel` (linear, 0 to 1) on the recorder's 0 to 1 scale the VAD reads. */
export function listenLevel(audioLevel: number | null): number {
  if (audioLevel == null || !(audioLevel > 0)) return meteringLevel(undefined);
  return meteringLevel(20 * Math.log10(Math.min(1, audioLevel)), "peak");
}

type Peer = ReturnType<typeof createRealtimePeer>;

/**
 * The words of the turn now heard, from the session's events: a fresh turn forgets the last
 * one's items (their late events are not its words), and the commit waits for its final text.
 */
function turnWords() {
  let transcript: DictationTranscript = EMPTY_TRANSCRIPT;
  const stale = new Set<string>();
  let commitSent = false;
  let commitSeen = false;
  let settle: (() => void) | null = null;
  return {
    onEvent: (event: Record<string, unknown>) => {
      if (typeof event.item_id === "string" && stale.has(event.item_id)) return;
      if (commitSent && (event.type === "input_audio_buffer.committed" || isEmptyCommitError(event))) commitSeen = true;
      transcript = applyTranscriptEvent(transcript, event);
      if (commitSeen && transcriptSettled(transcript)) settle?.();
    },
    /** A fresh turn: what the session holds so far (Raylem's voice, a pause) is dropped. */
    fresh: (peer: Peer) => {
      for (const segment of transcript.segments) stale.add(segment.id);
      transcript = EMPTY_TRANSCRIPT;
      commitSent = false;
      commitSeen = false;
      peer.send({ type: "input_audio_buffer.clear" });
    },
    /** Commit the turn and wait for its final text (or the deadline); the words heard. */
    commit: async (peer: Peer): Promise<string> => {
      commitSent = true;
      peer.send({ type: "input_audio_buffer.commit" });
      await new Promise<void>((resolve) => {
        const deadline = setTimeout(resolve, FINAL_WAIT_MS);
        settle = () => {
          clearTimeout(deadline);
          resolve();
        };
      });
      settle = null;
      return transcriptText(transcript);
    },
    /** The words heard so far, final or not. */
    text: () => transcriptText(transcript),
    /** The call closed: a wait for the final text ends now. */
    release: () => settle?.(),
  };
}

/**
 * The mic on a WebRTC call to the transcriber, connected through `exchange`; its events go to
 * `onEvent` and a failure to `onFail`. The mic starts silent. Rejects when it cannot open.
 */
async function connectSession(
  exchange: (offerSdp: string) => Promise<string>,
  onEvent: (event: Record<string, unknown>) => void,
  onFail: (error: Error) => void,
): Promise<{ peer: Peer; setMic: (on: boolean) => void }> {
  const webrtc = loadWebRtc();
  if (!webrtc) throw new Error("webrtc_unavailable");
  const { stream, audioTracks } = await openRealtimeMicrophone(webrtc, webRtcMicConstraints());
  const setMic = (on: boolean) => {
    for (const track of audioTracks) track.enabled = on;
  };
  setMic(false);
  const peer = createRealtimePeer(webrtc, stream, {
    onOpen: () => undefined,
    onMessage: onEvent,
    onPeerFailed: (message) => onFail(new Error(message)),
    onChannelFailed: (message) => onFail(new Error(message)),
  });
  try {
    const offer = await peer.createOffer();
    await peer.connect("", "", offer, undefined, async (_token, body) => ({ sdp: await exchange(body.sdp) }));
  } catch (error) {
    peer.closeChannel();
    peer.close();
    throw error;
  }
  return { peer, setMic };
}

/**
 * Open the mic and the call's transcriber; rejects when it cannot (no WebRTC in this build, the
 * mic, or the server opened no session), and the call keeps the clip ear. `exchange` trades the
 * phone's offer for OpenAI's answer over the call's socket.
 */
export async function openListenEar(options: {
  exchange: (offerSdp: string) => Promise<string>;
  handlers: ListenHandlers;
  now?: () => number;
}): Promise<LiveEar> {
  const { handlers } = options;
  const now = options.now ?? Date.now;
  const words = turnWords();
  let take: Take | null = null;
  let closed = false;
  /** A take that ended and waits for its final text: a failure meanwhile still sends it. */
  let ending: (VadOutcome & { type: "turn_ended" }) | null = null;
  let fail: (error: Error) => void = () => undefined;
  const { peer, setMic } = await connectSession(
    options.exchange,
    (event) => {
      if (!closed) words.onEvent(event);
    },
    (error) => fail(error),
  );

  const finish = async (current: Take, outcome: VadOutcome) => {
    if (current.done || closed || (outcome.type !== "no_speech" && outcome.type !== "turn_ended")) return;
    current.done = true;
    if (take === current) take = null;
    if (outcome.type === "no_speech") return handlers.onNoSpeech();
    ending = outcome;
    await sleep(STOP_TAIL_MS);
    if (closed) return;
    setMic(false);
    const text = await words.commit(peer);
    ending = null;
    if (closed) return;
    if (text) handlers.onUtterance({ text }, outcome.endedAt, outcome.speechMs);
    else handlers.onNoSpeech();
  };

  const onLevel = (current: Take, level: number) =>
    onEarLevel(current, take === current, level, now(), {
      bargeIn: handlers.onBargeIn,
      // Over Raylem's voice a long quiet is no utterance: the turn starts over.
      restart: () => words.fresh(peer),
      finish: (outcome) => void finish(current, outcome),
    });

  const meter = startMicMeter(LEVEL_POLL_MS, () => peer.micLevel(), () => {
    const current = take;
    if (!current || current.done) return null;
    return (level) => { if (current === take && !current.done) onLevel(current, listenLevel(level)); };
  });

  const close = async () => {
    if (closed) return;
    closed = true;
    take = null;
    words.release();
    clearInterval(meter);
    setMic(false);
    // The server hangs the session up when the call's socket closes.
    peer.closeChannel();
    peer.close();
  };
  fail = (error) => {
    if (closed) return;
    // Words already heard are the turn, not lost with the session: the take that ended and
    // waits for its final text, or the one the user is still speaking (review of #3111).
    const current = take && !take.done ? vadTap(take.vad, now()) : null;
    const heard = ending ?? (current?.type === "turn_ended" ? current : null);
    const text = heard ? words.text() : "";
    void close();
    if (heard && text) handlers.onUtterance({ text }, heard.endedAt, heard.speechMs);
    handlers.onFailed(error);
  };

  return {
    hearsOverPlayback: hearsOverReply(Platform.OS),
    listen: async (mode) => {
      if (closed) return;
      words.fresh(peer);
      take = { vad: startVad(now()), settings: mode === "over_playback" ? OVER_PLAYBACK : LISTENING, done: false };
      setMic(true);
    },
    keep: () => {
      if (take) take.settings = LISTENING;
    },
    endNow: () => {
      const current = take;
      if (current) void finish(current, vadTap(current.vad, now()));
    },
    stop: async () => {
      if (take) take.done = true;
      take = null;
      if (!closed) setMic(false);
    },
    close,
  };
}
