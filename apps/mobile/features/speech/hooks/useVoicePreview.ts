import { useCallback } from "react";

import { useAuth, useAuthUserReader } from "@/contexts/AuthContext";
import { previewVoice } from "@/features/speech/model/voicePreview";
import { hasPlanFeature } from "@/lib/plan";

/**
 * Settings → Voice: say the voice just picked ("Hi, I'm Heart."), on a plan that has the natural
 * voice. It says the voice a reply, and live talk, will really play in, read after the save.
 */
export function useVoicePreview(): (voice?: string | null) => void {
  const { token } = useAuth();
  const readUser = useAuthUserReader();
  return useCallback(
    (voice?: string | null) => {
      const user = readUser();
      if (!token || !user) return;
      if (!hasPlanFeature(user, "speech_tts")) return;
      const heard = voice ?? user.reply_voice_heard;
      if (!heard) return;
      void previewVoice(token, heard, user.locale);
    },
    [readUser, token],
  );
}
