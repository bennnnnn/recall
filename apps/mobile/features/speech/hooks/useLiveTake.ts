import { useEffect, useState } from "react";
import type { SharedValue } from "react-native-reanimated";

import type { ActionFeedbackApi } from "@/contexts/actionFeedbackCore";
import { useLatestRef } from "@/lib/latestRef";
import { sayUnlessOffline } from "@/lib/network/connectionLine";
import { reportRecoverableError } from "@/lib/reportRecoverableError";
import { createLiveTake, type LiveTake, type LiveTakeHost, type TakeLanding } from "@/features/speech/model/liveTake";
import { dictationFailureKey, dictationNeedsPlan } from "@/features/speech/model/voiceRefusal";

type Say = {
  feedback: ActionFeedbackApi | null;
  t: (key: string) => string;
  onPlanRequired?: () => void;
  /** False once a newer recording has started: a failure said after a connection check is stale then. */
  current?: () => boolean;
};

/** A refused or failed dictation: the plans for `not_in_plan`, else its message; one that got no
 * answer with the connection down is left to the chat's offline card (`useOfflineRetry`). */
export function sayDictationFailure(error: unknown, { feedback, t, onPlanRequired, current }: Say): void {
  if (dictationNeedsPlan(error) && onPlanRequired) {
    onPlanRequired();
    return;
  }
  const failure = dictationFailureKey(error);
  if (failure) sayUnlessOffline(error, () => { if (current?.() !== false) reportRecoverableError(feedback, t(failure)); });
}

/** What the composer mic's recorder gives the take (`useVoiceInput`), asked when the take needs it. */
type Recorder = Pick<LiveTakeHost, "dropRecording" | "meter" | "handOff" | "releaseAudio">;

type Options = Say & {
  recorder: () => Recorder;
  token: string | null;
  meterLevel: SharedValue<number>;
  setRecording: (on: boolean) => void;
  setTranscribing: (on: boolean) => void;
  onTranscript: (text: string, landing?: TakeLanding) => void;
};

/**
 * The composer mic's live take (`liveTake.ts`). Nothing of WebRTC loads here: the take
 * loads its call on the first mic tap, and says "fallback" where the app has none (Expo
 * Go), so the recording made from the tap is the take. Ended with the screen.
 */
export function useLiveTake(options: Options): LiveTake {
  const latest = useLatestRef(options);
  const [take] = useState(() =>
    createLiveTake({
      token: () => latest.current.token,
      setRecording: (on) => latest.current.setRecording(on),
      setTranscribing: (on) => latest.current.setTranscribing(on),
      setLevel: (level) => latest.current.meterLevel.set(level),
      onTranscript: (text, landing) => latest.current.onTranscript(text, landing),
      say: (key) => reportRecoverableError(latest.current.feedback, latest.current.t(key)),
      sayRefusal: (error, current) => sayDictationFailure(error, { ...latest.current, current }),
      dropRecording: () => latest.current.recorder().dropRecording(),
      meter: () => latest.current.recorder().meter(),
      handOff: (afterMs) => latest.current.recorder().handOff(afterMs),
      releaseAudio: () => latest.current.recorder().releaseAudio(),
    }),
  );
  useEffect(() => () => take.cancel(), [take]);
  return take;
}
