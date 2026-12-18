/**
 * Which voice reads a reply aloud on this phone: the natural (cloud) voice from POST /speech/tts,
 * or the phone's own. Not a secret: a file. Any older value (a model name) reads as the cloud.
 */
import { createFilePref } from "@/lib/storage/filePrefs";

export const TTS_DEVICE_MODEL = "device";
export const TTS_CLOUD_MODEL = "cloud";
type TtsVoiceSource = typeof TTS_DEVICE_MODEL | typeof TTS_CLOUD_MODEL;

export function normalizeTtsModel(raw: string | null | undefined): TtsVoiceSource {
  return raw === TTS_DEVICE_MODEL ? TTS_DEVICE_MODEL : TTS_CLOUD_MODEL;
}

const ttsModelPref = createFilePref<TtsVoiceSource>("recall.tts-model.txt", normalizeTtsModel);

export const { get: getTtsModel, set: setTtsModel, reset: resetTtsModelForTest } = ttsModelPref;
