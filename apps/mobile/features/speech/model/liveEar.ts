/**
 * Live talk's recorded-clip ear: one recording at a time on the phone's recorder
 * (`startVoiceRecording`), its level read by the VAD (`liveVad.ts`). The call uses it where the
 * call's transcriber (`liveListenEar.ts`) is not open: Expo Go, or a session that failed. It says when the user finished an utterance (with the
 * clip's file), when it heard nothing worth sending, and, while Raylem speaks on a phone that can
 * hear the user over it (`bargeInHeard`), when the user spoke over the reply.
 */
import { Platform } from "react-native";

import {
  LISTENING,
  OVER_PLAYBACK,
  startVad,
  vadLevel,
  vadTap,
  type VadOutcome,
  type VadSettings,
  type VadState,
} from "@/features/speech/model/liveVad";
import { reportFailure } from "@/lib/sentry";
import { deleteVoiceRecording, startVoiceRecording, type VoiceRecorder } from "@/lib/speech/voiceAudio";

/**
 * Whether the user can be heard over Raylem's own voice, to cut it off by speaking. Android's
 * `voice_communication` microphone cancels the phone's echo where the phone has a canceller, so
 * the ear listens on while the reply plays, at a raised level (`BARGE_IN_LEVEL`). expo-audio has
 * no voice-processing mode on iOS (its session never takes the `voiceChat` mode), so the mic
 * would hear the speaker and cut every reply off itself: there, a tap on the face interrupts.
 */
export function bargeInHeard(os: string = Platform.OS): boolean {
  return os === "android";
}

type EarMode = "listening" | "over_playback";

/** What the user said: the recorded clip (the caller sends and deletes it), or the words the call's transcriber wrote (`liveListenEar.ts`). */
export type Utterance = { file: string } | { text: string };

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
    handlers.onUtterance({ file }, outcome.endedAt, outcome.speechMs);
  };

  const onLevel = (current: Take, level: number) => {
    if (current.done || take !== current) return;
    const step = vadLevel(current.vad, level, now(), current.settings);
    current.vad = step.state;
    if (step.outcome.type === "speech_started" && current.settings === OVER_PLAYBACK) {
      handlers.onBargeIn();
      return;
    }
    if (step.outcome.type === "no_speech" && current.settings === OVER_PLAYBACK) {
      // Over Raylem's voice a long quiet is no utterance either: start the recording over.
      current.vad = startVad(now());
      return;
    }
    void finish(current, step.outcome);
  };

  const stop = async () => {
    generation += 1;
    const current = take;
    take = null;
    await drop(current);
  };
  return {
    hearsOverPlayback: bargeInHeard(),
    listen: async (mode) => {
      generation += 1;
      const mine = generation;
      const previous = take;
      take = null;
      await drop(previous);
      try {
        const recorder = await startVoiceRecording(mode === "over_playback" ? { androidSource: "voice_communication" } : {});
        if (!recorder) throw new Error("microphone_unavailable");
        if (mine !== generation) {
          await deleteVoiceRecording(await stopRecorder(recorder));
          return;
        }
        const current: Take = {
          recorder,
          vad: startVad(now()),
          settings: mode === "over_playback" ? OVER_PLAYBACK : LISTENING,
          unsubscribe: () => undefined,
          done: false,
        };
        take = current;
        current.unsubscribe = recorder.subscribeMetering((level) => onLevel(current, level));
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
