import { useCallback, useLayoutEffect, useRef, useState, type Dispatch, type SetStateAction } from "react";

import { useAuthOptional } from "@/contexts/AuthContext";
import type { UpgradeSource } from "@/features/billing/components/UpgradeSheet";
import { composerThreadKey } from "@/features/chat/model/composerThreadDraft";
import { type TakeLanding, useVoiceInput } from "@/features/speech/hooks/useVoiceInput";
import {
  dictationAnchor,
  draftWithDictation,
  type TextCaret,
} from "@/features/chat/model/dictationDraft";
import { messageTooLong } from "@/features/chat/model/messageLimit";
import type { User } from "@/lib/api";
import { hasPlanFeature } from "@/lib/plan";
import { useLatestRef } from "@/lib/latestRef";
import { useRetryOnTop } from "@/ui/hooks/useRetryOnTop";

type Options = {
  token: string | null;
  user: User | null;
  routeChatId: string | undefined;
  setInput: Dispatch<SetStateAction<string>>;
  /** The composer's draft as last committed: a take sent with Send goes out with it. */
  inputRef: { readonly current: string };
  /** Sends the composer's whole text (the chat's `handleSend`): Send tapped during a take. */
  sendDraft: (text: string) => unknown;
  /** Opens the plans: a plan without dictation, or the server's refusal of a take. */
  openUpgrade: (source: UpgradeSource) => void;
  t: (key: string) => string;
};

type LandTakeOptions = Pick<Options, "setInput" | "inputRef" | "sendDraft"> & {
  /** The thread the take was started in, and the composer's thread now. */
  voiceCaptureThreadRef: { readonly current: string };
  composerThreadRef: { readonly current: string };
  /** Where the take began in the field; read once, as the words land. */
  caretRef: { current: TextCaret | null };
};

/**
 * Where a take's whole text goes: the draft, at the caret it began at; and out with the draft
 * when Send ended the take (`sendMarkRef`, set by that tap, one mark per tap).
 */
function useLandTake({ voiceCaptureThreadRef, composerThreadRef, caretRef, setInput, inputRef, sendDraft }: LandTakeOptions) {
  const sendMarkRef = useRef<object | null>(null);
  const sendDraftRef = useLatestRef(sendDraft);
  const landTake = useCallback((text: string, landing?: TakeLanding) => {
    // A take with words missing (its start lost, a stretch failed or never final) lands in the
    // draft for the user to check, even after Send.
    const sending = sendMarkRef.current != null && !landing?.cut;
    sendMarkRef.current = null;
    if (voiceCaptureThreadRef.current !== composerThreadRef.current) return;
    const caret = caretRef.current;
    caretRef.current = null;
    if (!sending) {
      setInput((prev) => draftWithDictation(dictationAnchor(prev, caret), text));
      return;
    }
    const next = draftWithDictation(dictationAnchor(inputRef.current, caret), text);
    setInput(next);
    // Too long for a message: the words stay in the draft and the composer's note says why.
    if (text.trim() && !messageTooLong(next)) sendDraftRef.current(next);
  }, [voiceCaptureThreadRef, composerThreadRef, caretRef, inputRef, sendDraftRef, setInput]);
  return { landTake, sendMarkRef };
}

/**
 * The composer mic: a take lands in the thread it was started in, at the caret where it
 * began (after the draft when the field was not being edited), never over text the user
 * had typed. A take's words reach the draft once, whole, as the take ends (the field is
 * hidden during a take, the waveform in its place): a take cancelled, a chat left mid-take
 * or a failed send restored never finds half-heard words in a draft.
 * A route change drops the open take, and a plan without dictation opens the plans
 * instead of recording.
 *
 * Send during a take (owner, 2026-12-05: Send takes the stop's place) ends it and sends the
 * draft with the take's words once they land. Only that tap sends: the time limit or a
 * dropped call leave the words in the draft (a chat left drops the take). A take that heard
 * nothing sends nothing, and one with words missing (its start lost, a stretch failed or never
 * final) lands in the draft to be checked.
 */
export function useComposerDictation({
  token,
  user,
  routeChatId,
  setInput,
  inputRef,
  sendDraft,
  openUpgrade,
  t,
}: Options) {
  const composerThread = composerThreadKey(
    typeof routeChatId === "string" ? routeChatId : undefined,
  );
  const composerThreadRef = useLatestRef(composerThread);
  const voiceCaptureThreadRef = useRef(composerThread);
  const caretRef = useRef<TextCaret | null>(null);
  const { landTake, sendMarkRef } = useLandTake({
    voiceCaptureThreadRef, composerThreadRef, caretRef, setInput, inputRef, sendDraft,
  });

  // Through the mic's own tap, so a take started from Allow belongs to the chat open by then.
  const tapMicRef = useRef<() => void>(() => {});
  const askAgain = useRetryOnTop(tapMicRef);
  const {
    voiceInputAvailable,
    voiceRecording,
    voiceTranscribing,
    voiceMeterLevel,
    toggleVoiceInput,
    finishRecording,
    cancelVoiceInput: cancelTake,
  } = useVoiceInput({
    token,
    onTranscript: landTake,
    // The server refused: the plan has no voice input (the app's copy was stale).
    onPlanRequired: () => openUpgrade("voice"),
    onAskAgain: askAgain,
    t,
  });

  const cancelVoiceInput = useCallback(() => {
    sendMarkRef.current = null;
    cancelTake();
  }, [cancelTake, sendMarkRef]);

  useLayoutEffect(() => {
    cancelVoiceInput();
  }, [routeChatId, cancelVoiceInput]);

  // The launch cache holds the plan last seen: until the server says the plan, the take goes
  // and the server decides (its refusal opens the plans above), never an offer on a stale plan.
  const planKnown = useAuthOptional()?.profileValidated ?? true;
  const canDictate = !planKnown || hasPlanFeature(user, "speech_transcription");
  /** The mic. `caret` is the field's selection while it is being edited, else none. */
  const handleToggleVoiceInput = useCallback((caret?: TextCaret | null) => {
    if (!voiceRecording && !voiceTranscribing) {
      // Don't record what the plan cannot send; show the plans instead.
      if (!canDictate) {
        openUpgrade("voice");
        return;
      }
      voiceCaptureThreadRef.current = composerThreadRef.current;
      caretRef.current = caret ?? null;
    }
    void toggleVoiceInput();
  }, [canDictate, toggleVoiceInput, voiceRecording, voiceTranscribing, openUpgrade, composerThreadRef]);
  useLayoutEffect(() => { tapMicRef.current = handleToggleVoiceInput; });

  /** Send was tapped and the take's words are landing: Send shows busy (not for the time limit). */
  const [voiceSending, setVoiceSending] = useState(false);
  /** Send during a take: ends it, and sends once its words land. A second tap does nothing. */
  const sendVoiceTake = useCallback(async () => {
    if (!voiceRecording || sendMarkRef.current) return;
    const mark = {};
    sendMarkRef.current = mark;
    setVoiceSending(true);
    try {
      await finishRecording();
    } finally {
      // Nothing heard, a failed transcription or a cancel: the next take starts unmarked.
      if (sendMarkRef.current === mark) sendMarkRef.current = null;
      setVoiceSending(false);
    }
  }, [voiceRecording, finishRecording, sendMarkRef]);

  return {
    voiceInputAvailable,
    voiceRecording,
    voiceTranscribing,
    voiceSending,
    voiceMeterLevel,
    toggleVoiceInput: handleToggleVoiceInput,
    sendVoiceTake,
    cancelVoiceInput,
  };
}
