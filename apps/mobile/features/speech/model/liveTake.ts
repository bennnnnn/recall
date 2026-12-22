import { transcribeSpeech } from "@/lib/api";
import { reportFailure } from "@/lib/sentry";
import { deleteVoiceRecording, VOICE_MAX_RECORDING_MS } from "@/lib/speech/voiceAudio";
import type { DictationText, LiveDictation } from "@/features/speech/model/liveDictation";
import { liveDictationFallsBack, liveDictationUnavailable } from "@/features/speech/model/voiceRefusal";
import { sleep } from "@/lib/scheduleTimeout";

/** How a take's text landed: `cut` when words may be missing (its start was lost, or the
 * call's last words never came back final), so the user should check it before it goes. */
export type TakeLanding = { cut: boolean };

/** The tap's recording at the handoff: whether it heard speech, and its file once stopped. */
export type PreRoll = { heardSpeech: boolean; file: Promise<string | null> };

/** What a live take asks of the composer mic (`useVoiceInput`), which records from the tap. */
export type LiveTakeHost = {
  token: () => string | null;
  setRecording: (on: boolean) => void;
  setTranscribing: (on: boolean) => void;
  setLevel: (level: number) => void;
  /** `cut`: words may be missing (said so already): it lands in the draft, never sent. */
  onTranscript: (text: string, landing?: TakeLanding) => void;
  /** Says a dictation message by its i18n key. */
  say: (key: string) => void;
  /** A refusal the upload would meet too (the plan, the day's cap), said as it always was;
   * `current` turns false once a newer take has started (a say after a connection check). */
  sayRefusal: (error: unknown, current?: () => boolean) => void;
  /** The server refused the take: the tap's recording is dropped, sent nowhere. */
  dropRecording: () => void;
  /** What the recorder hears now: `quiet` when no speech (a seam there splits no word). */
  meter: () => { quiet: boolean; db: number | undefined };
  /**
   * The call has the mic: the recorder leaves the composer now (its level, its time limit)
   * and stops `afterMs` later, leaving the audio session as the call needs it.
   */
  handOff: (afterMs: number) => PreRoll;
  /** The call has let the mic go: the audio session may go back to playback. */
  releaseAudio: () => void;
};

/**
 * How a start ended: the call has the mic ("live"), the recording is the whole take
 * ("fallback": no WebRTC, no live dictation, a call that could not be made), the server
 * refused the take ("refused"), or the take was stopped or cancelled first ("stopped").
 */
type LiveTakeStart = "live" | "fallback" | "refused" | "stopped";

export type LiveTake = {
  /** Opens the call beside the tap's recording, and hands the mic over once it is up. */
  start: () => Promise<void>;
  /** The stop of a take the call has: the recording's words, then the call's. */
  finish: () => Promise<string | null>;
  /**
   * Stops a call still connecting: the recording is the whole take. The take's id when the
   * server minted one, so the clip is charged to it (one take, one voice input).
   * `recordingHeard`: the clip is sent, so the take keeps its charge for it.
   */
  abandon: (recordingHeard: boolean) => string | null;
  cancel: () => void;
  /** The call has the mic, or its last words are landing. */
  busy: () => boolean;
};

const METER_REST = 0.12;
// The seam waits this long at most for a pause, so it splits no word.
const SEAM_WAIT_MS = 1_200;
const SEAM_POLL_MS = 50;
/**
 * The recorder runs on this long after the call's mic goes live. Both are capturing then, so
 * the seam has no gap: the call's mic turns on within a frame (10 ms) of its call, the
 * recorder's stop reaches the native side a few ms after its own, and a recorder may drop the
 * last buffer it had not encoded (tens of ms). 100 ms is shorter than any spoken word, so at
 * most part of one sound is heard by both; but each transcriber may finish that half-heard word
 * from what surrounds it, so the same word can open the call's text and close the recording's
 * (`takeText` says it once). Only at a seam cut mid-sound: the handoff waits for a pause, and a
 * word repeated across a quiet seam was said twice ("No." then "No, that's wrong").
 */
const HANDOFF_OVERLAP_MS = 100;

// The WebRTC call loads on the first mic tap, never with the chat screen.
function loadLiveDictation() {
  return import("@/features/speech/model/liveDictation");
}

/** Where the take is, for the phone's log (dev builds only): enough to see the seam. */
function logTake(stage: string, detail?: Record<string, unknown>): void {
  if (!__DEV__) return;
  console.info(`[Dictation] ${stage}`, detail ?? "");
}

/**
 * The tap's recording's words; `error` when its upload failed (the words are then lost);
 * `midSound` when the handoff found no pause and cut the recording while the user spoke.
 */
type PreRollText = { text: string; error?: unknown; midSound?: boolean };

const NO_PRE_ROLL: Promise<PreRollText> = Promise.resolve({ text: "" });

/** The take in progress. `gen` moves on at every start, stop and cancel. */
type TakeState = {
  gen: number;
  startedAt: number;
  callId: string | null;
  /**
   * This take's recording heard speech and is sent under it: the take keeps its charge.
   * One box per take: a take's end may ask it after the next take has started.
   */
  heard: { value: boolean };
  /** The call is up and waits for a pause to take the mic. */
  connected: LiveDictation | null;
  /** The call has the mic. */
  live: LiveDictation | null;
  /** A stopped take whose last words are still landing: a cancel hangs it up too. */
  finishing: LiveDictation | null;
  starting: AbortController | null;
  preRoll: Promise<PreRollText>;
  preRollAbort: AbortController | null;
  timer: ReturnType<typeof setTimeout> | null;
};

function clearTimer(state: TakeState): void {
  if (state.timer != null) clearTimeout(state.timer);
  state.timer = null;
}

/** The most words the seam can hold twice: a half-heard word, finished by both transcribers. */
const SEAM_WORDS = 2;

/**
 * Sentence punctuation at a word's edges, in the app's languages: what one transcriber adds and
 * the other leaves off ("want," and "want"). A sign inside or after a word is part of it: "1.5"
 * is not "15", nor "C++" "C" (review of #3198).
 */
const OPENING_PUNCTUATION = `"“”„‘’'«»(¿¡`;
const SENTENCE_MARKS = `.,!?;:…।።፣፤`;
const CLOSING_PUNCTUATION = `"“”‘’'«»)${SENTENCE_MARKS}`;
const EDGE_PUNCTUATION = new RegExp(`^[${OPENING_PUNCTUATION}]+|[${CLOSING_PUNCTUATION}]+$`, "gu");
// A seam word's marks, with the space French puts between a mark and its word ("viens ?").
const OPENING = new RegExp(`^[${OPENING_PUNCTUATION}\\s]*`, "u");
const CLOSING = new RegExp(`[${CLOSING_PUNCTUATION}\\s]*$`, "u");
const SENTENCE_END = new RegExp(`[${SENTENCE_MARKS}]`, "gu");
/** Marks that open the word after them when they stand alone ("« Oui", "¿ qué"). */
const OPENS_NEXT = /^[«¿¡(„]+$/u;

function spaced(text: string): string[] {
  return text.trim().split(/\s+/).filter(Boolean);
}

/** A word as two transcribers may each write it: in lower case, its sentence punctuation off. */
function seamWord(word: string): string {
  return word.toLocaleLowerCase().replace(/\s+/gu, "").replace(EDGE_PUNCTUATION, "");
}

/**
 * Words with their marks: a mark written apart ("viens ?", "« Oui »", French) is part of the
 * word it belongs to, so it is never compared as a word of its own (review of #3198).
 */
function seamTokens(text: string): string[] {
  const words: string[] = [];
  let opening = "";
  for (const token of spaced(text)) {
    if (seamWord(token) !== "") {
      words.push(opening + token);
      opening = "";
    } else if (words.length > 0 && !OPENS_NEXT.test(token)) {
      words[words.length - 1] += ` ${token}`;
    } else {
      opening += `${token} `;
    }
  }
  if (opening) words.push(opening.trim());
  return words;
}

/**
 * The recording's copy of a word said across the seam, kept in its case, with its marks as the
 * call heard them: the call opens a quote or a question the recording left out ("“hello", "¿qué"),
 * and the recording, cut mid-sentence, often ends a sentence the call goes on with ("I want." and
 * "want two" are "I want two"); a quote or bracket the recording closed stays (review of #3198).
 */
function seamCopy(recorded: string, heard: string): string {
  const opens = (word: string) => OPENING.exec(word)?.[0] ?? "";
  const ends = (word: string) => CLOSING.exec(word)?.[0] ?? "";
  const word = recorded.slice(opens(recorded).length, recorded.length - ends(recorded).length);
  const opening = opens(heard) || opens(recorded);
  const closing = ends(heard) || ends(recorded).replace(SENTENCE_END, "").trimEnd();
  return opening + word + closing;
}

/**
 * The recording's words and the call's, in the order they were said. At a seam cut mid-sound
 * (`midSound`), words the recording ends on and the call opens with were said once ("I want"
 * and "want two": "I want two", voice review 2026-12-21). At a quiet seam, or anywhere else, a
 * repetition is the user's own and stays (review of #3198).
 */
export function takeText(preRoll: string, live: string, midSound = false): string {
  if (!midSound) return [...spaced(preRoll), ...spaced(live)].join(" ");
  const before = seamTokens(preRoll);
  const after = seamTokens(live);
  const ending = before.map(seamWord);
  for (let size = Math.min(SEAM_WORDS, ending.length, after.length); size > 0; size -= 1) {
    const opening = after.slice(0, size).map(seamWord);
    const said = ending.slice(ending.length - size);
    if (opening.every((word, at) => word === said[at])) {
      const first = before.length - size;
      for (let at = 0; at < size; at += 1) before[first + at] = seamCopy(before[first + at]!, after[at]!);
      after.splice(0, size);
      break;
    }
  }
  return [...before, ...after].join(" ");
}

function isEmptyTranscript(error: unknown): boolean {
  return error instanceof Error && (error.message === "transcribe_empty" || error.message === "recording_empty");
}

/** Sends the tap's recording to be transcribed under the take; its file is deleted after. */
async function transcribePreRoll(
  token: string,
  { heardSpeech, file }: PreRoll,
  callId: string,
  signal: AbortSignal,
): Promise<PreRollText> {
  const uri = await file;
  try {
    // Quiet until the call was up (the user waited for the wave): nothing to send.
    if (!heardSpeech || signal.aborted) return { text: "" };
    // Speech was heard, but the recording came back with no file: its words are lost.
    if (!uri) return { text: "", error: new Error("preroll_lost") };
    const text = await transcribeSpeech(token, uri, signal, callId);
    logTake("preroll-text", { text });
    return { text };
  } catch (error) {
    if (isEmptyTranscript(error)) return { text: "" };
    return { text: "", error };
  } finally {
    void deleteVoiceRecording(uri);
  }
}

/** True until a newer take starts (each take has its own `heard` box). */
function thisTake(state: TakeState): () => boolean {
  const box = state.heard;
  return () => state.heard === box;
}

/**
 * The take's whole text lands, or what it heard is said to be nothing (or why). Words that may
 * be missing are said, and the text waits in the draft to be checked, even after Send.
 */
export function landTake(host: LiveTakeHost, preRoll: PreRollText, live: DictationText, current?: () => boolean): string | null {
  logTake("take-text", { preRoll: preRoll.text, live: live.text, complete: live.complete });
  const text = takeText(preRoll.text, live.text, preRoll.midSound);
  if (preRoll.error && text) {
    // The call's words land, but what was said while it connected is lost: say so.
    reportFailure("live_dictation", preRoll.error);
    host.say("chat.voice_preroll_failed");
  } else if (!live.complete && text) {
    // A stretch failed, the wait for the last words ran out, or the call dropped mid-take.
    host.say("chat.voice_words_missing");
  }
  if (!text) {
    if (preRoll.error) host.sayRefusal(preRoll.error, current);
    // Speech reached the call but its words were lost (a stretch that failed): not silence. A stop
    // left unanswered with nothing heard is still silence.
    else host.say(!live.complete && live.heard ? "chat.voice_transcribe_failed" : "chat.voice_transcribe_empty");
    return null;
  }
  host.onTranscript(text, { cut: Boolean(preRoll.error) || !live.complete });
  return text;
}

/**
 * Waits for a pause in what the recorder hears, at most `SEAM_WAIT_MS`: the levels it read, and
 * whether it found the pause (`quiet`) or ran out of time while the user spoke.
 */
async function waitForSeam(host: LiveTakeHost, stillOwn: () => boolean): Promise<{ heard: (number | null)[]; quiet: boolean }> {
  const heard: (number | null)[] = [];
  for (let waited = 0; waited < SEAM_WAIT_MS && stillOwn(); waited += SEAM_POLL_MS) {
    const { quiet, db } = host.meter();
    heard.push(db == null ? null : Math.round(db));
    if (quiet) return { heard, quiet: true };
    await sleep(SEAM_POLL_MS);
  }
  return { heard, quiet: false };
}

/** One take's host and state: what every step below reads and moves on. */
type Take = { host: LiveTakeHost; state: TakeState };

function releaseWhenClosed({ host, state }: Take, call: LiveDictation): void {
  void call.closed.then(() => {
    // A newer take's call has the mic (or is about to): playback mode would cut it.
    if (state.connected || state.live) return;
    host.releaseAudio();
  });
}

function cancelTake(take: Take): void {
  const { state } = take;
  state.gen += 1;
  state.starting?.abort();
  state.starting = null;
  for (const call of [state.connected, state.live, state.finishing]) {
    if (!call) continue;
    call.cancel();
    releaseWhenClosed(take, call);
  }
  state.connected = null;
  state.live = null;
  state.finishing = null;
  state.preRollAbort?.abort();
  state.preRollAbort = null;
  state.preRoll = NO_PRE_ROLL;
  clearTimer(state);
}

/** The call dropped: before the handoff the recording runs on as the take; after it, what
 *  the call heard lands after the recording's words. */
async function onDropped(take: Take, own: number, error: Error, text: string): Promise<void> {
  const { host, state } = take;
  if (own !== state.gen) return;
  const current = thisTake(state);
  reportFailure("live_dictation", error);
  if (state.connected) {
    releaseWhenClosed(take, state.connected);
    state.connected = null;
    return;
  }
  const call = state.live;
  if (!call) return;
  state.live = null;
  clearTimer(state);
  releaseWhenClosed(take, call);
  host.setRecording(false);
  host.setLevel(METER_REST);
  host.setTranscribing(true);
  const preRoll = await state.preRoll;
  if (own !== state.gen) return;
  host.setTranscribing(false);
  // The call ended mid-take: what it heard may stop mid-sentence.
  if (takeText(preRoll.text, text, preRoll.midSound) || preRoll.error) landTake(host, preRoll, { text, complete: false }, current);
  else host.say("chat.voice_transcribe_failed");
}

/** The stop of a take the call has: its last words land within about a second. */
async function finishTake(take: Take): Promise<string | null> {
  const { host, state } = take;
  const call = state.live;
  if (!call) return null;
  const own = state.gen;
  const current = thisTake(state);
  state.live = null;
  state.finishing = call;
  clearTimer(state);
  host.setRecording(false);
  host.setTranscribing(true);
  host.setLevel(METER_REST);
  try {
    const [live, preRoll] = await Promise.all([call.finish(), state.preRoll]);
    if (own !== state.gen) return null;
    return landTake(host, preRoll, live, current);
  } finally {
    if (state.finishing === call) state.finishing = null;
    releaseWhenClosed(take, call);
    if (own === state.gen) host.setTranscribing(false);
  }
}

/**
 * The call has the mic: the recording stops a moment later and goes to be transcribed.
 * `midSound`: no pause was found, and the seam cut the user's speech.
 */
function handOff(take: Take, call: LiveDictation, token: string, midSound: boolean): void {
  const { host, state } = take;
  state.connected = null;
  state.live = call;
  call.unmute();
  const preRoll = host.handOff(HANDOFF_OVERLAP_MS);
  state.heard.value = preRoll.heardSpeech;
  const abort = new AbortController();
  state.preRollAbort = abort;
  state.preRoll = transcribePreRoll(token, preRoll, call.callId, abort.signal).then((said) => ({ ...said, midSound }));
  // The take's time limit runs from the tap; the server's from the connect, later.
  const left = VOICE_MAX_RECORDING_MS - (Date.now() - state.startedAt);
  state.timer = setTimeout(() => void finishTake(take), Math.max(0, Math.min(left, call.maxMs)));
  logTake("handoff", { atMs: Date.now() - state.startedAt });
}

/** A start that failed: the recording is the whole take, or the refusal is said. */
function startFailed({ host, state }: Take, error: unknown): LiveTakeStart {
  if (liveDictationFallsBack(error)) {
    if (!liveDictationUnavailable(error)) reportFailure("live_dictation", error);
    logTake("fallback", { error: error instanceof Error ? error.message : typeof error });
    return "fallback";
  }
  host.dropRecording();
  host.sayRefusal(error, thisTake(state));
  return "refused";
}

/** The call is up: at a pause it takes the mic, unless the take ended meanwhile. */
async function takeOver(take: Take, own: number, call: LiveDictation, token: string): Promise<LiveTakeStart> {
  const { host, state } = take;
  state.starting = null;
  state.connected = call;
  logTake("call-ready", { atMs: Date.now() - state.startedAt });
  const { heard, quiet } = await waitForSeam(host, () => own === state.gen);
  // The levels the recorder read while the call's mic was open: -160 throughout means the
  // phone gave the recording silence while the call captured.
  logTake("seam", { waitedMs: heard.length * SEAM_POLL_MS, recorderDb: heard });
  if (own !== state.gen || state.connected !== call) return "stopped";
  handOff(take, call, token, !quiet);
  return "live";
}

async function startTake(take: Take): Promise<LiveTakeStart> {
  const { host, state } = take;
  const token = host.token();
  if (!token) return "fallback";
  state.gen += 1;
  const own = state.gen;
  state.startedAt = Date.now();
  state.callId = null;
  const heard = { value: false };
  state.heard = heard;
  state.preRoll = NO_PRE_ROLL;
  state.preRollAbort = null;
  const dictation = await loadLiveDictation().catch((error: unknown) => {
    reportFailure("live_dictation", error); // the recording is the take
    return null;
  });
  if (own !== state.gen) return "stopped";
  // Expo Go has no WebRTC: the recording is the take.
  if (!dictation?.isLiveDictationAvailable()) return "fallback";
  const controller = new AbortController();
  state.starting = controller;
  try {
    const call = await dictation.startLiveDictation({
      token,
      signal: controller.signal,
      handlers: {
        onMinted: (callId) => {
          if (own === state.gen) state.callId = callId;
        },
        recordingHeard: () => heard.value,
        onLevel: (level) => {
          if (own === state.gen && state.live) host.setLevel(level);
        },
        onDropped: (error, text) => void onDropped(take, own, error, text),
      },
    });
    if (own === state.gen) return await takeOver(take, own, call, token);
    call.cancel();
    releaseWhenClosed(take, call);
    return "stopped";
  } catch (error) {
    // Only the take's own cancel stops quietly: a request that hit its deadline rejects
    // with an AbortError too, and falls back to the recording like any failed call.
    if (own !== state.gen || controller.signal.aborted) return "stopped";
    return startFailed(take, error);
  } finally {
    if (state.starting === controller) state.starting = null;
  }
}

/**
 * One live take at a time for the composer mic (owner, 2026-12-05: no "Starting…", nothing
 * lost). The composer records from the tap; this opens the call beside it, with its mic
 * muted. Once the call is up, at a pause, the call's mic goes live and the recorder stops
 * `HANDOFF_OVERLAP_MS` later; the recording is transcribed under the take, and its words go
 * before the call's at the stop, whichever came back first. A call that cannot be made leaves
 * the recording as the whole take, and a stop before the call is up does too.
 */
export function createLiveTake(host: LiveTakeHost): LiveTake {
  const take: Take = {
    host,
    state: {
      gen: 0,
      startedAt: 0,
      callId: null,
      heard: { value: false },
      connected: null,
      live: null,
      finishing: null,
      starting: null,
      preRoll: NO_PRE_ROLL,
      preRollAbort: null,
      timer: null,
    },
  };
  const { state } = take;
  return {
    start: async () => {
      // How the start ended, for the phone's log: "fallback" means the recording is the take.
      logTake("start", { outcome: await startTake(take) });
    },
    finish: () => finishTake(take),
    abandon: (recordingHeard) => {
      const callId = state.callId;
      // Not minted yet: the clip pays for itself, and the mint, when it lands, is given back.
      if (callId != null) state.heard.value = recordingHeard;
      cancelTake(take);
      logTake("abandoned", { minted: callId != null, atMs: Date.now() - state.startedAt });
      return callId;
    },
    cancel: () => cancelTake(take),
    busy: () => state.live != null || state.finishing != null,
  };
}
