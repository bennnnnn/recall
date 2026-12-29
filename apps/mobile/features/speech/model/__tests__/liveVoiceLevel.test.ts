import { followClip, onLiveVoiceLevel, sayLiveVoiceLevel } from "@/features/speech/model/liveVoiceLevel";

let heard: number[] = [];
let stopListening = () => undefined as void;

beforeEach(() => {
  jest.useFakeTimers();
  heard = [];
  stopListening = onLiveVoiceLevel((level) => heard.push(level));
});
afterEach(() => {
  stopListening();
  jest.useRealTimers();
});

it("tells every level to who listens, until it stops", () => {
  sayLiveVoiceLevel(0.5);
  stopListening();
  sayLiveVoiceLevel(0.9);
  expect(heard).toEqual([0.5]);
});

it("says the level of the sound being heard, by the player's clock", () => {
  const clip = followClip([10, 20, 30, 40, 50, 60, 0, 0, 90]);
  jest.advanceTimersByTime(200);
  // Loading: nothing is heard yet, so the face rests.
  expect(new Set(heard)).toEqual(new Set([0]));
  heard = [];
  clip.at(0, true);
  jest.advanceTimersByTime(100);
  expect(heard).toEqual([0.2, 0.3]);
  heard = [];
  // The player is further on than time alone says: the face goes where the voice is.
  clip.at(0.3, true);
  jest.advanceTimersByTime(100);
  expect(heard).toEqual([0, 0.9]);
  clip.stop();
});

it("rests when the voice stops, stalls or has no levels", () => {
  const clip = followClip(new Array(100).fill(80));
  clip.at(0.1, true);
  jest.advanceTimersByTime(50);
  expect(heard.at(-1)).toBe(0.8);
  clip.at(0.2, false);
  jest.advanceTimersByTime(50);
  expect(heard.at(-1)).toBe(0);
  clip.at(0.2, true);
  jest.advanceTimersByTime(600); // no word from the player
  expect(heard.at(-1)).toBe(0);
  clip.stop();
  heard = [];
  const unread = followClip([]);
  unread.at(0.1, true);
  jest.advanceTimersByTime(500);
  unread.stop();
  expect(new Set(heard)).toEqual(new Set([0]));
});
