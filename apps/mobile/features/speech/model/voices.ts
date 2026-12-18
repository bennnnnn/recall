import type { User } from "@/lib/api";

type ReplyVoice = { id: string; female: boolean };

/** Gemini Flash-Lite TTS's voices: it reads replies in Russian, Turkish and Amharic. */
const GEMINI_REPLY_VOICES: readonly ReplyVoice[] = [
  { id: "kore", female: true },
  { id: "zephyr", female: true },
  { id: "leda", female: true },
  { id: "aoede", female: true },
  { id: "puck", female: false },
  { id: "charon", female: false },
  { id: "fenrir", female: false },
  { id: "orus", female: false },
];

/**
 * Settings → Voice, by app language: the voices of the engine that reads a reply aloud in that
 * language (Kokoro for these five, Gemini for the rest), for Listen and live talk alike, so the
 * voice picked is the voice heard. The server's `models/voice_catalog.py` holds the same lists;
 * both are held to `docs/fixtures/reply_voices.json`.
 */
export const REPLY_VOICES: Readonly<Record<string, readonly ReplyVoice[]>> = {
  en: [
    { id: "af_heart", female: true },
    { id: "af_bella", female: true },
    { id: "af_nicole", female: true },
    { id: "af_kore", female: true },
    { id: "af_sarah", female: true },
    { id: "bf_emma", female: true },
    { id: "am_michael", female: false },
    { id: "am_fenrir", female: false },
    { id: "am_puck", female: false },
    { id: "bm_george", female: false },
  ],
  es: [
    { id: "ef_dora", female: true },
    { id: "em_alex", female: false },
  ],
  fr: [{ id: "ff_siwis", female: true }],
  hi: [
    { id: "hf_alpha", female: true },
    { id: "hf_beta", female: true },
    { id: "hm_omega", female: false },
    { id: "hm_psi", female: false },
  ],
  pt: [
    { id: "pf_dora", female: true },
    { id: "pm_alex", female: false },
  ],
  ru: GEMINI_REPLY_VOICES,
  tr: GEMINI_REPLY_VOICES,
  am: GEMINI_REPLY_VOICES,
};

/** The Reply voice picker's voices for an app language (English's for one it lacks). */
export function replyVoicesFor(locale: string | null | undefined): readonly ReplyVoice[] {
  const code = (locale ?? "en").trim().toLowerCase().split("-")[0] ?? "en";
  return REPLY_VOICES[code] ?? REPLY_VOICES.en ?? [];
}

/** "af_heart" → "Heart", "kore" → "Kore". Names are not translated. */
export function replyVoiceLabel(id: string): string {
  const name = id.includes("_") ? id.slice(id.indexOf("_") + 1) : id;
  return name.charAt(0).toUpperCase() + name.slice(1);
}

/**
 * The voice the Settings page's Voice row names: the voice heard, the one a tap on Listen plays
 * and live talk speaks in; else null.
 */
export function heardVoiceLabel(
  user: Pick<User, "reply_voice_heard"> | null | undefined,
): string | null {
  return user?.reply_voice_heard ? replyVoiceLabel(user.reply_voice_heard) : null;
}

/**
 * The key of the voice a reply's Listen clips depend on: the voice picked. A change asks for the
 * clips anew. Null when none is picked.
 */
export function listenVoiceKey(user: Pick<User, "reply_voice"> | null | undefined): string | null {
  return user?.reply_voice ?? null;
}
