import { onLiveVoiceLevel, sayLiveVoiceLevel, sayLiveVoiceLevelOf, voiceLevelOf } from "@/features/speech/model/liveVoiceLevel";

const tone = (amplitude: number) => Array.from({ length: 256 }, (_, i) => amplitude * Math.sin(i / 4));

describe("the voice's level", () => {
  it("is 0 for silence and for nothing at all", () => {
    expect(voiceLevelOf([])).toBe(0);
    expect(voiceLevelOf(new Array(256).fill(0))).toBe(0);
  });

  it("rests in a pause and fills out for full speech, louder always higher", () => {
    const whisper = voiceLevelOf(tone(0.004));
    const quiet = voiceLevelOf(tone(0.03));
    const speech = voiceLevelOf(tone(0.2));
    expect(whisper).toBe(0);
    expect(quiet).toBeGreaterThan(0);
    expect(speech).toBeGreaterThan(quiet);
    expect(voiceLevelOf(tone(1))).toBe(1);
  });

  it("is told to every face listening, until it stops", () => {
    const heard: number[] = [];
    const stop = onLiveVoiceLevel((level) => heard.push(level));
    sayLiveVoiceLevel(0.5);
    stop();
    sayLiveVoiceLevel(0.9);
    expect(heard).toEqual([0.5]);
  });
});

// Audit of 2026-12-20: every run of samples a clip played was measured, though with Reduce
// Motion (or no face on screen) nothing listened.
describe("sayLiveVoiceLevelOf", () => {
  /** Samples that count how often they are read. */
  function countedFrames(): { frames: readonly number[]; reads: () => number } {
    let reads = 0;
    const frames = new Proxy([0.5, -0.5, 0.25], {
      get(target, key, receiver) {
        reads += 1;
        return Reflect.get(target, key, receiver);
      },
    });
    return { frames, reads: () => reads };
  }

  it("reads no samples when nothing listens", () => {
    const { frames, reads } = countedFrames();
    sayLiveVoiceLevelOf(frames);
    expect(reads()).toBe(0);
  });

  it("says the samples' level to a listener", () => {
    const heard = jest.fn();
    const stop = onLiveVoiceLevel(heard);
    sayLiveVoiceLevelOf([0.5, -0.5, 0.5, -0.5]);
    stop();
    expect(heard).toHaveBeenCalledWith(voiceLevelOf([0.5, -0.5, 0.5, -0.5]));
  });
});
