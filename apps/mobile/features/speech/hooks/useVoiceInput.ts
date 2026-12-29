import { useCallback, useEffect, useLayoutEffect, useRef, useState, type RefObject } from "react";
import { AppState } from "react-native";
import { useSharedValue } from "react-native-reanimated";

import { transcribeSpeech } from "@/lib/api";
import { useActionFeedbackOptional } from "@/contexts/actionFeedbackCore";
import { useKeepAwakeWhile } from "@/hooks/useKeepAwakeWhile";
import { useLatestRef } from "@/lib/latestRef";
import { reportRecoverableError } from "@/lib/reportRecoverableError";
import { reportFailure } from "@/lib/sentry";
import { stopReadAloud } from "@/features/speech/model/readAloudSession";
import { sayDictationFailure, useLiveTake } from "@/features/speech/hooks/useLiveTake";
import { realtimeMicOpen } from "@/features/speech/model/openMics";
import { createTapRecorder } from "@/features/speech/model/tapRecorder";
import type { TakeLanding } from "@/features/speech/model/liveTake";
import {
  deleteVoiceRecording,
  isVoiceInputAvailable,
  loadExpoAudio,
  preparePlaybackAudioMode,
  requestVoicePermission,
  startVoiceRecording,
  VOICE_MAX_RECORDING_MS,
} from "@/lib/speech/voiceAudio";
import { showPermissionOff } from "@/lib/permissionOff";

export type { TakeLanding };

type Options = {
  token: string | null;
  /**
   * The take's whole text, once: at the stop, or as a dropped live call ends the take.
   * `landing.cut`: words may be missing (its start was lost, a stretch failed or its final
   * text never came; said so already), so it must not go out unread.
   */
  onTranscript: (text: string, landing?: TakeLanding) => void;
  t: (key: string) => string;
  /** The server said the plan has no voice input (403 `not_in_plan`): show the plans. */
  onPlanRequired?: () => void;
};

/**
 * Leaving the app ends a take as its time limit does: what was said is kept. On Android a
 * background app's mic hears silence until the limit, and that silence was transcribed and
 * counted. Only a take that records: the mic's permission prompt sends the app to the
 * background for a moment while a start awaits it; a start that lands while the app is away
 * ends at once.
 */
function useFinishOnBackground(recording: boolean, finish: RefObject<() => Promise<string | null>>) {
  const recordingRef = useLatestRef(recording);
  useEffect(() => {
    const sub = AppState.addEventListener("change", (next) => {
      if (next === "background" && recordingRef.current) void finish.current();
    });
    return () => sub.remove();
  }, [recordingRef, finish]);
  // A start that resolved after the app left (a tap, then home within its few hundred ms)
  // begins a take no "background" event will reach: it ends as it begins.
  useEffect(() => {
    if (recording && AppState.currentState === "background") void finish.current();
  }, [recording, finish]);
}

/**
 * The composer mic. It records from the tap (owner, 2026-12-05: no "Starting…", and nothing
 * said while a call connects is lost). Where the app has WebRTC (a dev build) a live call
 * opens beside the recording and takes the mic once it is up (`useLiveTake`), and the
 * recording's words go before the call's; elsewhere, when that call cannot be made, or when
 * the stop comes before it is up, the recording is the take and is uploaded at the stop.
 */
export function useVoiceInput({ token, onTranscript, t, onPlanRequired }: Options) {
  const feedback = useActionFeedbackOptional();
  const [tap] = useState(createTapRecorder);
  const captureGenRef = useRef(0);
  /** A start is awaiting permission or the native recorder. */
  const startingRef = useRef(false);
  const maxTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const finishRecordingRef = useRef<() => Promise<string | null>>(async () => null);
  const startRecordingRef = useRef<() => Promise<boolean>>(async () => false);
  const transcribeAbortRef = useRef<AbortController | null>(null);
  const [recording, setRecording] = useState(false);
  const [transcribing, setTranscribing] = useState(false);
  useKeepAwakeWhile("dictation", recording || transcribing);
  // The live level, every 60 ms while dictating: a shared value only the waveform reads.
  // As state it re-rendered the whole chat screen 16 times a second.
  const meterLevel = useSharedValue(0.12);
  const [voiceInputAvailable, setVoiceInputAvailable] = useState(false);
  const clearMaxTimer = useCallback(() => {
    if (maxTimerRef.current != null) clearTimeout(maxTimerRef.current);
    maxTimerRef.current = null;
  }, []);

  const stopRecording = useCallback(async (): Promise<string | null> => {
    clearMaxTimer();
    const active = tap.detach();
    setRecording(false);
    meterLevel.set(0.12);
    if (!active) return null;
    try {
      return await active.stop();
    } catch (error) {
      reportFailure("dictation", error);
      return null;
    }
  }, [tap, meterLevel, clearMaxTimer]);

  const recorder = useCallback(() => ({
    handOff: (afterMs: number) => {
      clearMaxTimer(); // the take keeps its own time limit now
      return tap.handOff(afterMs);
    },
    meter: () => tap.meter(),
    // The server refused the take (the plan, the day's cap): the recording goes, unsent.
    dropRecording: () => {
      captureGenRef.current += 1;
      void stopRecording().then(deleteVoiceRecording);
    },
    // A recorder handed over left the session in record mode for the call; once the call has
    // let the mic go, read-aloud must not play through the earpiece. Not while a new take records.
    releaseAudio: () => {
      if (!tap.active() && !startingRef.current && !realtimeMicOpen()) void preparePlaybackAudioMode();
    },
  }), [tap, stopRecording, clearMaxTimer]);
  const live = useLiveTake({
    token, meterLevel, setRecording, setTranscribing, onTranscript, onPlanRequired, feedback, t, recorder,
  });

  useEffect(() => { setVoiceInputAvailable(isVoiceInputAvailable()); }, []);

  /** Says there is no mic here; false, the start's answer. */
  const showUnavailable = useCallback(() => {
    reportRecoverableError(feedback, t("chat.voice_unavailable_body"));
    return false;
  }, [feedback, t]);

  const startRecording = useCallback(async (): Promise<boolean> => {
    // `recording` turns true once the recorder runs: a second tap before then opened a second.
    if (!token || recording || transcribing || startingRef.current) return false;
    startingRef.current = true;
    // Cancel and unmount bump this; a start that resolves after either must
    // release the mic itself, because no one is left to stop it.
    const gen = captureGenRef.current;
    try {
      const mod = loadExpoAudio();
      if (!mod) return showUnavailable();
      // A reply read aloud stops first: the mic took down Recall's own voice as the message.
      stopReadAloud();
      const permission = await requestVoicePermission(mod);
      if (gen !== captureGenRef.current) return false;
      if (!permission.granted) {
        showPermissionOff(feedback, "microphone", permission.canAskAgain ? () => void startRecordingRef.current() : null);
        return false;
      }
      const next = await startVoiceRecording();
      if (gen !== captureGenRef.current) {
        if (next) void next.stop().then(deleteVoiceRecording).catch(() => undefined);
        return false;
      }
      if (!next) return showUnavailable();
      tap.attach(next, (level) => meterLevel.set(level));
      setRecording(true);
      clearMaxTimer();
      maxTimerRef.current = setTimeout(() => {
        void finishRecordingRef.current();
      }, VOICE_MAX_RECORDING_MS);
      // The call opens beside the recording, and takes the mic once it is up.
      void live.start();
      return true;
    } catch (error) {
      reportFailure("dictation", error);
      if (gen === captureGenRef.current) {
        setRecording(false);
        reportRecoverableError(feedback, t("chat.voice_start_failed"));
      }
      return false;
    } finally {
      startingRef.current = false;
    }
  }, [token, recording, transcribing, t, showUnavailable, feedback, meterLevel, live, clearMaxTimer, tap]);

  const finishRecording = useCallback(async (): Promise<string | null> => {
    if (!token) return null;
    if (live.busy()) return live.finish();
    const heardSpeech = tap.heardSpeech();
    // Stopped before the call took the mic: the recording is the whole take, charged to it.
    const callId = live.abandon(heardSpeech);
    const gen = captureGenRef.current;
    setTranscribing(true);
    const uri = await stopRecording();
    if (gen !== captureGenRef.current || !uri || !heardSpeech) void deleteVoiceRecording(uri);
    if (gen !== captureGenRef.current) return null;
    if (!uri || !heardSpeech) {
      setTranscribing(false);
      reportRecoverableError(feedback, t("chat.voice_recording_empty"));
      return null;
    }
    const controller = new AbortController();
    transcribeAbortRef.current = controller;
    try {
      const text = await transcribeSpeech(token, uri, controller.signal, callId);
      if (gen !== captureGenRef.current) return null;
      onTranscript(text);
      return text;
    } catch (error) {
      if (gen === captureGenRef.current) sayDictationFailure(error, { feedback, t, onPlanRequired, current: () => gen === captureGenRef.current });
      return null;
    } finally {
      // Sent or not, the recording is not kept (code-health audit LEAK-04).
      void deleteVoiceRecording(uri);
      if (transcribeAbortRef.current === controller) transcribeAbortRef.current = null;
      if (gen === captureGenRef.current) setTranscribing(false);
    }
  }, [token, live, stopRecording, onTranscript, onPlanRequired, feedback, t, tap]);

  useLayoutEffect(() => { finishRecordingRef.current = finishRecording; startRecordingRef.current = startRecording; }); // for the time limit; for Allow
  useFinishOnBackground(recording, finishRecordingRef);

  const cancelVoiceInput = useCallback(() => {
    captureGenRef.current += 1;
    transcribeAbortRef.current?.abort();
    transcribeAbortRef.current = null;
    live.cancel();
    void stopRecording().then(deleteVoiceRecording);
    setTranscribing(false);
  }, [stopRecording, live]);

  const toggleRecording = useCallback(async () => {
    if (transcribing) return;
    if (!voiceInputAvailable) {
      showUnavailable();
      return;
    }
    if (recording) {
      await finishRecording();
      return;
    }
    await startRecording();
  }, [transcribing, voiceInputAvailable, recording, finishRecording, startRecording, showUnavailable]);

  useEffect(() => {
    return () => {
      // A start still awaiting the recorder stops it when it arrives.
      captureGenRef.current += 1;
      transcribeAbortRef.current?.abort();
      transcribeAbortRef.current = null;
      clearMaxTimer();
      const active = tap.detach();
      if (active) {
        void active.stop().then(deleteVoiceRecording).catch(() => undefined);
      }
    };
  }, [clearMaxTimer, tap]);

  return {
    voiceInputAvailable,
    voiceRecording: recording,
    voiceTranscribing: transcribing,
    voiceMeterLevel: meterLevel,
    toggleVoiceInput: toggleRecording,
    startRecording,
    finishRecording,
    cancelVoiceInput,
  };
}
