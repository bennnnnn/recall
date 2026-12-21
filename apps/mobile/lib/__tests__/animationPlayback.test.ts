import {
  lapsLeftAfterHold,
  playbackStart,
  remainingPlaybackDuration,
} from "@/lib/animationPlayback";

describe("physics animation pause and resume", () => {
  it("continues from a paused frame", () => {
    expect(playbackStart(0.42)).toBe(0.42);
    expect(remainingPlaybackDuration(1600, 0.42)).toBe(928);
    expect(remainingPlaybackDuration(4000, 0.75)).toBe(1000);
  });

  it("replays from the beginning only after reaching the end", () => {
    expect(playbackStart(1)).toBe(0);
  });

  it("safely clamps invalid progress", () => {
    expect(playbackStart(-2)).toBe(0);
    expect(playbackStart(Number.NaN)).toBe(0);
    expect(remainingPlaybackDuration(1600, 4)).toBe(1);
  });
});

describe("lapsLeftAfterHold", () => {
  // A run that first finishes 1 s of its lap, then goes round 4 s a lap, 3 laps to go.
  it.each([
    ["held while finishing its lap", 500, 3],
    ["held at the end of that lap", 1000, 3],
    ["held in its first lap round", 1001, 2],
    ["held a lap and a half round", 7000, 1],
    ["held past every lap", 60_000, 0],
  ])("%s", (_label, elapsed, left) => {
    expect(lapsLeftAfterHold(3, elapsed, 1000, 4000)).toBe(left);
  });
});
