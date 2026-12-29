/**
 * The microphone as it is heard: 16-bit mono PCM a tenth of a second at a time (expo-audio's
 * `AudioStream`), for live talk, which sends the user's words while they speak. A recording's file
 * can only be read once it is over (`voiceAudio.ts`).
 */
import { Platform } from "react-native";

import { sleep } from "@/lib/scheduleTimeout";
import { loadExpoAudio, preparePlaybackAudioMode } from "@/lib/speech/voiceAudio";

const SAMPLE_RATE = 16_000;
/** No sound for this long from a microphone that is on: another app or a call took it. */
const SILENT_MIC_MS = 3_000;
/**
 * expo-audio's iOS side turns the audio session off 100 ms after a clip ends, and does not count
 * this microphone as using it: opened sooner, it would go deaf under it. The wait is over by then.
 */
const IOS_SESSION_SETTLES_MS = 150;

export type MicStream = { stop: () => Promise<void> };

type MicStreamHandlers = {
  onSamples: (samples: Int16Array, sampleRate: number) => void;
  /** The microphone stopped by itself; no more samples come. `heard`: some had. */
  onEnded: (heard: boolean) => void;
};

/** Opens the microphone; throws when this phone cannot stream it. */
export async function startMicStream({ onSamples, onEnded }: MicStreamHandlers): Promise<MicStream> {
  const mod = loadExpoAudio();
  if (!mod?.AudioModule.AudioStream) throw new Error("mic_stream_unavailable");
  if (Platform.OS === "ios") await sleep(IOS_SESSION_SETTLES_MS);
  await mod.setAudioModeAsync({ allowsRecording: true, playsInSilentMode: true });
  const stream = new mod.AudioModule.AudioStream({ sampleRate: SAMPLE_RATE, channels: 1, encoding: "int16" });
  let open = true;
  let heard = false;
  let timer: ReturnType<typeof setTimeout> | undefined;
  const release = () => {
    open = false;
    clearTimeout(timer);
    subscription.remove();
    stream.stop();
    stream.release();
  };
  const waitForSound = () => {
    clearTimeout(timer);
    timer = setTimeout(() => {
      if (!open) return;
      release();
      onEnded(heard);
    }, SILENT_MIC_MS);
  };
  const subscription = stream.addListener("audioStreamBuffer", (buffer) => {
    if (!open) return;
    heard = true;
    waitForSound();
    onSamples(new Int16Array(buffer.data), buffer.sampleRate);
  });
  try {
    await stream.start();
  } catch (error) {
    release();
    await preparePlaybackAudioMode();
    throw error;
  }
  waitForSound();
  return {
    stop: async () => {
      if (open) release();
      await preparePlaybackAudioMode();
    },
  };
}
