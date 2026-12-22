import { useCallback, type MutableRefObject } from "react";

import type { LiveTalkSpeakEvent } from "@/features/speech/model/liveTalkEvents";
import type { LiveTalkPhase } from "@/features/speech/model/liveTalkLogic";
import type { LiveCallView } from "@/features/speech/model/liveTalkCall";

type SettledTurn = Extract<LiveTalkSpeakEvent, { type: "done" }>;

type Options = {
  visibleRef: MutableRefObject<boolean>;
  /** Puts a live line in the thread (the user's words, the reply's so far). */
  applyEvent: (event: LiveTalkSpeakEvent, turnId: string, chatId: string) => void;
  /** A turn the server saved: its rows take the live lines' place (`useLiveTalkPersistence`). */
  settle: (event: SettledTurn, turnId: string, chatId: string) => void;
  setPhase: (phase: LiveTalkPhase) => void;
  setVoicePlaying: (playing: boolean) => void;
};

/**
 * Interprets the call's events (`liveTalkCall.ts`) for the screen: its view drives the face
 * while the call is shown, a transcript or the reply's words so far go in the thread, and a
 * settled turn is handed to persistence. The call itself (socket, ear, voice) stays in the
 * call; this never touches audio.
 */
export function useLiveTalkEvents({ visibleRef, applyEvent, settle, setPhase, setVoicePlaying }: Options) {
  const onView = useCallback(
    (view: LiveCallView) => {
      if (!visibleRef.current) return;
      setPhase(view.phase);
      setVoicePlaying(view.voicePlaying);
    },
    [visibleRef, setPhase, setVoicePlaying],
  );
  const onThread = useCallback(
    (turnId: string, event: LiveTalkSpeakEvent, chatId: string) => {
      if (event.type === "done") return settle(event, turnId, chatId);
      applyEvent(event, turnId, chatId);
    },
    [applyEvent, settle],
  );
  return { onView, onThread };
}
