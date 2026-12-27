import { useCallback, useEffect, useRef } from "react";
import { useFocusEffect } from "expo-router";

import { useAuth, useAuthUserReader } from "@/contexts/AuthContext";
import { dropPendingPreview, previewVoice } from "@/features/speech/model/voicePreview";
import { hasPlanFeature } from "@/lib/plan";

/**
 * Settings → Voice: says the voice picked ("Hi, I'm Heart."), on a plan that has the natural
 * voice. Called at the pick, it silences an earlier pick still on its way and gives what to call
 * once this one is saved. A pick says nothing
 * once the page is left (a late one cut off a reply being read aloud) or the app's language has
 * changed: the server speaks the language it has saved, which may still be the other one.
 */
export function useVoicePreview(): (voice: string) => () => void {
  const { token, user: shown } = useAuth();
  const readUser = useAuthUserReader();
  const locale = shown?.locale;
  /** Moves on when the page is left or the language changes: an earlier pick is dropped. */
  const visit = useRef(0);
  const leave = useCallback(() => {
    visit.current += 1;
    dropPendingPreview();
  }, []);
  // A page opened from Settings leaves this one mounted under it: losing focus is leaving.
  useFocusEffect(useCallback(() => leave, [leave]));
  useEffect(() => leave, [leave, locale]);
  return useCallback(
    (voice) => {
      const own = visit.current;
      dropPendingPreview();
      return () => {
        const user = readUser();
        if (own !== visit.current || !token || !user || !hasPlanFeature(user, "speech_tts")) return;
        void previewVoice(token, voice, user.locale);
      };
    },
    [readUser, token],
  );
}
