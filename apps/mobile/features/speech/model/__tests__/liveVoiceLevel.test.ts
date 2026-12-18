import { onLiveVoiceLevel, sayLiveVoiceLevel, voiceLevelOf } from "@/features/speech/model/liveVoiceLevel";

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
