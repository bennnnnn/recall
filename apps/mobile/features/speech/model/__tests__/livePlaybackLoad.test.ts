import { createLivePlayback } from "@/features/speech/model/livePlayback";
import { onLiveVoiceLevel } from "@/features/speech/model/liveVoiceLevel";

// A clip's player was made only once its turn came, so the voice waited for it to load.
type Status = { playing: boolean; currentTime: number; didJustFinish?: boolean };
const mockPlayers: { path: string; play: jest.Mock; remove: jest.Mock; say: (status: Status) => void }[] = [];
const mockDelete = jest.fn(async (_path: string) => undefined);
jest.mock("@/lib/speech/voiceAudio", () => ({
  loadExpoAudio: () => ({
    createAudioPlayer: (path: string) => {
      let say: (status: Status) => void = () => undefined;
      const player = {
        path, play: jest.fn(), pause: jest.fn(), remove: jest.fn(),
        say: (status: Status) => say(status),
        addListener: (_event: string, listener: typeof say) => { say = listener; return { remove: jest.fn() }; },
      };
      mockPlayers.push(player);
      return player;
    },
  }),
}));
let mockFiles = 0;
jest.mock("@/lib/accountFiles", () => ({ newAccountFile: () => `clip-${(mockFiles += 1)}` }));
jest.mock("expo-file-system/legacy", () => ({
  EncodingType: { Base64: "base64" },
  writeAsStringAsync: async () => undefined,
  deleteAsync: (path: string) => mockDelete(path),
}));
jest.mock("@/lib/sentry", () => ({ reportFailure: jest.fn() }));

const settle = async () => { for (let i = 0; i < 10; i += 1) await Promise.resolve(); };

beforeEach(() => { mockPlayers.length = 0; mockFiles = 0; jest.clearAllMocks(); });

function twoClips() {
  const playback = createLivePlayback({ onClipStarted: jest.fn(), onPlayingChange: jest.fn(), onDrained: jest.fn() });
  playback.enqueue("t1", 0, "QQ==", "audio/wav", []);
  playback.enqueue("t1", 1, "QQ==", "audio/wav", []);
  return playback;
}

it("loads the next clip while one plays, and plays that one player", async () => {
  const playback = twoClips();
  await settle();
  expect(mockPlayers.map((player) => player.play.mock.calls.length)).toEqual([1, 0]);
  mockPlayers[0]!.say({ playing: true, currentTime: 0.5 });
  mockPlayers[0]!.say({ playing: false, currentTime: 1, didJustFinish: true });
  await settle();
  expect(mockPlayers).toHaveLength(2);
  expect(mockPlayers[1]!.play).toHaveBeenCalledTimes(1);
  expect(mockPlayers[0]!.remove).toHaveBeenCalledTimes(1);
  playback.stop();
});

it("lets go of a clip loaded but never played", async () => {
  const playback = twoClips();
  await settle();
  playback.stop();
  await settle();
  expect(mockPlayers[1]!.play).not.toHaveBeenCalled();
  expect(mockPlayers.map((player) => player.remove.mock.calls.length)).toEqual([1, 1]);
  expect(mockDelete).toHaveBeenCalledWith("clip-2");
});

it("moves the face with the clip being heard, by its own levels", async () => {
  jest.useFakeTimers();
  const heard: number[] = [];
  const quiet = onLiveVoiceLevel((level) => heard.push(level));
  const playback = createLivePlayback({ onClipStarted: jest.fn(), onPlayingChange: jest.fn(), onDrained: jest.fn() });
  playback.enqueue("t1", 0, "QQ==", "audio/wav", [0, 0, 70, 70]);
  await settle();
  mockPlayers[0]!.say({ playing: true, currentTime: 0.05 });
  jest.advanceTimersByTime(50);
  expect(heard.at(-1)).toBe(0.7);
  playback.stop();
  expect(heard.at(-1)).toBe(0);
  quiet();
  jest.useRealTimers();
});
