/**
 * Settings → Voice: a voice picked says its name ("Hi, I'm Heart."), spoken by the engine
 * that will speak it (`POST /speech/voice-preview`). Each clip is asked for once per voice
 * and app language, kept for the app's run, and played once on each pick. Only the latest
 * pick plays: an earlier pick's clip that arrives after it is kept, never played.
 */
import { speechApi, type VoicePreviewClip } from "@/features/speech/api";
import { playVoicePreview, stopVoicePreview } from "@/features/speech/model/pronunciation";
import { reportFailure } from "@/lib/sentry";

/** The same for every account (a voice saying its name): no account data. */
const clips = new Map<string, VoicePreviewClip>();
/** Moves on at every pick: a pick still fetching when a newer one came plays nothing. */
let pick = 0;

function clipKey(voice: string, locale: string): string {
  return `${voice}:${locale}`;
}

/** Say ``voice``'s name in it; best effort (a failure, or no plan for it, plays nothing). */
export async function previewVoice(token: string, voice: string, locale: string): Promise<boolean> {
  const key = clipKey(voice, locale);
  const own = ++pick;
  try {
    let clip = clips.get(key);
    if (!clip) {
      clip = await speechApi.voicePreview(token, voice);
      if (!clip?.audio_base64) return false;
      clips.set(key, clip);
    }
    if (own !== pick) return false;
    const played = await playVoicePreview(clip.audio_base64, clip.content_type);
    return played.ok;
  } catch (error) {
    reportFailure("voice_preview", error);
    return false;
  }
}

/** Another voice was picked, or Settings left: a preview still on its way, or playing, stops. */
export function dropPendingPreview(): void {
  pick += 1;
  stopVoicePreview();
}

export function resetVoicePreviewsForTest(): void {
  clips.clear();
  pick = 0;
}
