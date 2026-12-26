import { useCallback, useEffect, useRef } from "react";

import { useAuth, useAuthUserReader } from "@/contexts/AuthContext";
import { dropPendingPreview, previewVoice } from "@/features/speech/model/voicePreview";
import { hasPlanFeature } from "@/lib/plan";

/**
 * Settings → Voice: say the voice just picked ("Hi, I'm Heart."), on a plan that has the natural
 * voice. It says the voice a reply, and live talk, will really play in, read after the save.
 * Once the page is left nothing more is said: a late one cut off a reply being read aloud.
 */
export function useVoicePreview(): (voice?: string | null) => void {
  const { token } = useAuth();
  const readUser = useAuthUserReader();
  const left = useRef(false);
  useEffect(() => {
    left.current = false;
    return () => {
      left.current = true;
      dropPendingPreview();
    };
  }, []);
  return useCallback(
    (voice?: string | null) => {
      const user = readUser();
      if (left.current || !token || !user) return;
      if (!hasPlanFeature(user, "speech_tts")) return;
      const heard = voice ?? user.reply_voice_heard;
      if (!heard) return;
      void previewVoice(token, heard, user.locale);
    },
    [readUser, token],
  );
}
