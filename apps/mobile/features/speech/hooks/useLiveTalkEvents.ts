import { useCallback, type MutableRefObject } from "react";

import type { useActionFeedbackOptional } from "@/contexts/actionFeedbackCore";
import type { Message } from "@/lib/api";
import type { LiveTalkSpeakEvent } from "@/features/speech/model/liveTalkEvents";
import type { createLiveTalkTurns } from "@/features/speech/model/liveTalkTurns";
import {
  liveTalkCallEnds, liveTalkCallErrorKey,
  type LiveTalkCallTrouble, type LiveTalkGate, type LiveTalkPhase,
} from "@/features/speech/model/liveTalkLogic";
import type { RealtimeVoiceEvent } from "@/features/speech/model/realtimeVoice";
import { reportRecoverableError } from "@/lib/reportRecoverableError";

type Options = {
  visibleRef: MutableRefObject<boolean>;
  sourcesRef: MutableRefObject<Message["search_sources"]>;
  turns: ReturnType<typeof createLiveTalkTurns>;
  applyEvent: (event: LiveTalkSpeakEvent, turnId: string) => void;
  setVoicePlaying: (playing: boolean) => void;
  setPhase: (phase: LiveTalkPhase) => void;
  closeRef: MutableRefObject<() => void>;
  alertForGate: (gate: LiveTalkGate) => void;
  feedback: ReturnType<typeof useActionFeedbackOptional>;
  t: (key: string) => string;
};

/**
 * An error or interruption inside a call. A renewal the server refused for good ends the call
 * as a refused save does: a lapsed plan opens the plans (which read the account again), any
 * other refusal its own words; it said "Could not start live talk." with no
 * plans. Anything else is said, and a lost connection or the phone taking the audio hangs up.
 */
function onCallTrouble(
  trouble: LiveTalkCallTrouble,
  { close, alertForGate, feedback, t }: {
    close: () => void;
    alertForGate: (gate: LiveTalkGate) => void;
    feedback: ReturnType<typeof useActionFeedbackOptional>;
    t: (key: string) => string;
  },
): void {
  if (trouble.type === "error" && trouble.gate) {
    close();
    alertForGate(trouble.gate);
    return;
  }
  reportRecoverableError(feedback, t(liveTalkCallErrorKey(trouble)));
  // The same hang-up as the user's: the turn so far is saved and the call ended once.
  if (liveTalkCallEnds(trouble)) close();
}

/** Interprets realtime audio/transcript events for the current call's turn and displayed phase. */
export function useLiveTalkEvents({
  visibleRef, sourcesRef, turns, applyEvent, setVoicePlaying, setPhase, closeRef, alertForGate, feedback, t,
}: Options) {
  return useCallback(
    (event: RealtimeVoiceEvent) => {
      const dropped = !visibleRef.current && event.type !== "connected";
      if (dropped) return;
      if (event.type === "output_audio") return setVoicePlaying(event.playing);
      if (event.type === "connected") {
        setPhase("recording");
        return;
      }
      if (event.type === "speech_started") {
        // The turn before is saved now, or once its own line lands (liveTalkTurns).
        turns.utterance(event.turnId ?? String(Date.now()));
        sourcesRef.current = [];
        setPhase("recording");
        return;
      }
      if (event.type === "response_interrupted") {
        // Transcripts run ahead of the audio, so the unspoken text is not saved,
        // nor a "Stopped" label as if Recall said it: the turn keeps the user's
        // line alone. OpenAI truncates its own conversation buffer.
        if (turns.current()) applyEvent({ type: "assistant_cut" }, turns.assistant(""));
        turns.replied();
        setPhase("recording");
        return;
      }
      if (event.type === "search_sources") {
        sourcesRef.current = event.sources;
        const turn = turns.current();
        if (turn?.assistantText) applyEvent({ type: "assistant", text: turn.assistantText, sources: event.sources }, turn.id);
        return;
      }
      if (event.type === "speech_stopped") {
        setPhase(event.replying ? "thinking" : "recording");
        return;
      }
      if (event.type === "response_started") {
        turns.replyStarted();
        setPhase("thinking");
        return;
      }
      if (event.type === "user_transcript") {
        // Shown above the reply it prompted, then saved with it (a turn waiting for it saves now).
        const turnId = turns.turnFor(event.turnId);
        if (!turnId) return;
        applyEvent({ type: "user", text: event.text }, turnId);
        turns.user(turnId, event.text);
        return;
      }
      if (event.type === "assistant_transcript") {
        applyEvent({ type: "assistant", text: event.text, sources: sourcesRef.current }, turns.assistant(event.text));
        setPhase("speaking");
        return;
      }
      if (event.type === "response_done") {
        turns.replied();
        setPhase("idle");
        return;
      }
      if (event.type === "error" || event.type === "interrupted") {
        setPhase("idle");
        onCallTrouble(event, { close: () => closeRef.current(), alertForGate, feedback, t });
      }
    },
    [alertForGate, applyEvent, feedback, t, turns, visibleRef, sourcesRef, setVoicePlaying, setPhase, closeRef],
  );

}
