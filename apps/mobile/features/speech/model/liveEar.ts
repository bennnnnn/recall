/**
 * Live talk's recorded-clip ear: one recording at a time on the phone's recorder
 * (`startVoiceRecording`), its level read by the VAD (`liveVad.ts`). The call uses it where
 * the phone cannot stream its microphone (`liveStreamEar.ts`). It says when the user finished an utterance (with the
 * clip's file) and when it heard nothing worth sending. It never listens while Raylem speaks: the
 * recorder's mic would hear the speaker, so a tap on the face interrupts.
 */
import {
  LISTENING,
  onEarLevel,
  startVad,
  vadTap,
  type VadOutcome,
  type VadSettings,
  type VadState,
} from "@/features/speech/model/liveVad";
import { reportFailure } from "@/lib/sentry";
import { deleteVoiceRecording, startVoiceRecording, type VoiceRecorder } from "@/lib/speech/voiceAudio";

type EarMode = "listening" | "over_playback";

/**
 * What the user said: the recorded clip (the caller sends and deletes it), `leadMs` of it before
 * the speech began; the sound the server already has, sent as it was said
 * (`liveStreamEar.ts`); or the words the call's transcriber wrote (`liveListenEar.ts`).
 */
export type Utterance = { file: string; leadMs: number } | { early: string; leadMs: number } | { text: string };

export type EarHandlers = {
  /** The utterance ended: what was said, when the user stopped, how long they spoke. */
  onUtterance: (utterance: Utterance, endedAt: number, speechMs: number) => void;
  onNoSpeech: () => void;
  /** Speech over Raylem's voice: the recording goes on as the user's turn. */
  onBargeIn: () => void;
  onError: (error: unknown) => void;
};

export type LiveEar = {
  /** It hears the user over Raylem's own voice, so it listens while the reply plays. */
  hearsOverPlayback: boolean;
  /** A fresh recording in `mode`; the one running, if any, is dropped. */
  listen: (mode: EarMode) => Promise<void>;
  /** The recording over playback becomes the user's turn (its speech already began). */
  keep: () => void;
  /** The user tapped: the utterance ends now. */
  endNow: () => void;
  /** Stop and drop the recording, if any. */
  stop: () => Promise<void>;
  /** The call is over: let the mic go. */
  close: () => Promise<void>;
};

/** The recording's file, or null when it could not be stopped (reported). */
function stopRecorder(recorder: VoiceRecorder): Promise<string | null> {
  return recorder.stop().catch((error: unknown) => {
    reportFailure("live_talk", error);
    return null;
  });
}

type Take = { recorder: VoiceRecorder; vad: VadState; settings: VadSettings; unsubscribe: () => void; done: boolean };

export function createLiveEar(handlers: EarHandlers, now: () => number = Date.now): LiveEar {
  let take: Take | null = null;
  /** Bumped by every listen and stop: a recording that starts after it was replaced is dropped. */
  let generation = 0;

  const drop = async (current: Take | null) => {
    if (!current) return;
    current.done = true;
    current.unsubscribe();
    await deleteVoiceRecording(await stopRecorder(current.recorder));
  };

  const finish = async (current: Take, outcome: VadOutcome) => {
    if (current.done) return;
    if (outcome.type === "no_speech") {
      if (take === current) take = null;
      await drop(current);
      handlers.onNoSpeech();
      return;
    }
    if (outcome.type !== "turn_ended") return;
    current.done = true;
    current.unsubscribe();
    if (take === current) take = null;
    const file = await stopRecorder(current.recorder);
    if (!file) {
      handlers.onNoSpeech();
      return;
    }
    handlers.onUtterance({ file, leadMs: outcome.leadMs }, outcome.endedAt, outcome.speechMs);
  };

  const onLevel = (current: Take, level: number) =>
    onEarLevel(current, take === current, level, now(), {
      bargeIn: handlers.onBargeIn,
      // Over Raylem's voice a long quiet is no utterance: the recording goes on, its VAD fresh.
      restart: () => undefined,
      finish: (outcome) => void finish(current, outcome),
    });

  const stop = async () => {
    generation += 1;
    const current = take;
    take = null;
    await drop(current);
  };
  return {
    hearsOverPlayback: false,
    listen: async () => {
      generation += 1;
      const mine = generation;
      const previous = take;
      take = null;
      await drop(previous);
      try {
        const recorder = await startVoiceRecording();
        if (!recorder) throw new Error("microphone_unavailable");
        if (mine !== generation) {
          await deleteVoiceRecording(await stopRecorder(recorder));
          return;
        }
        const current: Take = {
          recorder,
          vad: startVad(now()),
          settings: LISTENING,
          unsubscribe: () => undefined,
          done: false,
        };
        take = current;
        const unmeter = recorder.subscribeMetering((level) => onLevel(current, level));
        const unended = recorder.subscribeEnded?.(() => {
          // The mic was taken mid-listen: no level will come again, so the VAD would never end
          // the turn. The call ends saying the microphone could not be used.
          if (take !== current || current.done) return;
          take = null;
          void drop(current);
          handlers.onError(new Error("microphone_stopped"));
        });
        current.unsubscribe = () => {
          unmeter();
          unended?.();
        };
      } catch (error) {
        if (mine === generation) handlers.onError(error);
      }
    },
    keep: () => {
      if (take) take.settings = LISTENING;
    },
    endNow: () => {
      const current = take;
      if (!current) return;
      void finish(current, vadTap(current.vad, now()));
    },
    stop,
    close: stop,
  };
}
