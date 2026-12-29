/**
 * The microphone as it is heard: 16-bit mono PCM a tenth of a second at a time (expo-audio's
 * `AudioStream`), for live talk, which sends the user's words while they speak. A recording's file
 * can only be read once it is over (`voiceAudio.ts`).
 */
import { loadExpoAudio, preparePlaybackAudioMode } from "@/lib/speech/voiceAudio";

const SAMPLE_RATE = 16_000;
/** No sound for this long from a microphone that is on: another app or a call took it. */
const SILENT_MIC_MS = 3_000;

export type MicStream = { stop: () => Promise<void> };

type MicStreamHandlers = {
  onSamples: (samples: Int16Array, sampleRate: number) => void;
  /** The microphone stopped by itself; no more samples come. */
  onEnded: () => void;
};

/** Opens the microphone; throws when this phone cannot stream it. */
export async function startMicStream({ onSamples, onEnded }: MicStreamHandlers): Promise<MicStream> {
  const mod = loadExpoAudio();
  if (!mod?.AudioModule.AudioStream) throw new Error("mic_stream_unavailable");
  await mod.setAudioModeAsync({ allowsRecording: true, playsInSilentMode: true });
  const stream = new mod.AudioModule.AudioStream({ sampleRate: SAMPLE_RATE, channels: 1, encoding: "int16" });
  let open = true;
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
      onEnded();
    }, SILENT_MIC_MS);
  };
  const subscription = stream.addListener("audioStreamBuffer", (buffer) => {
    if (!open) return;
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
