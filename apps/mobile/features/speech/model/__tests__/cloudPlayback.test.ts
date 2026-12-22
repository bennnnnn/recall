import { playbackStatusFinished } from "@/features/speech/model/cloudPlayback";

describe("cloudPlayback", () => {
  it("finishes on didJustFinish or currentTime at duration", () => {
    expect(playbackStatusFinished({ didJustFinish: true })).toBe(true);
    expect(playbackStatusFinished({ currentTime: 0.74, duration: 0.75 })).toBe(true);
    expect(playbackStatusFinished({ currentTime: 0.1, duration: 0.75 })).toBe(false);
  });

  it("takes a player that stopped at its clip's end as finished, but not one paused mid-clip", () => {
    expect(playbackStatusFinished({ sawPlaying: true, playing: false, currentTime: 11.8, duration: 12 })).toBe(true);
    // A call came in 2 s into a 12 s clip: the other 10 s are still to play.
    expect(playbackStatusFinished({ sawPlaying: true, playing: false, currentTime: 2, duration: 12 })).toBe(false);
    // A player that gives no duration: its stop is all there is to go by.
    expect(playbackStatusFinished({ sawPlaying: true, playing: false, currentTime: 2 })).toBe(true);
  });
});
