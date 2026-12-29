import { createLivePlayback } from "@/features/speech/model/livePlayback";

type ClipPlayer = NonNullable<Parameters<typeof createLivePlayback>[1]>;

jest.mock("@/lib/sentry", () => ({ reportFailure: jest.fn() }));

jest.mock("expo-file-system/legacy", () => ({
  deleteAsync: jest.fn(async () => undefined),
  writeAsStringAsync: jest.fn(async () => undefined),
  EncodingType: { Base64: "base64" },
}));
jest.mock("@/lib/accountFiles", () => ({ newAccountFile: () => "file:///clip" }));
jest.mock("@/lib/speech/voiceAudio", () => ({ loadExpoAudio: () => null }));

/**
 * A player whose clips end when the test says; it records what played and what was deleted.
 * A clip's audio moves at once, unless its file is named in `silent` (it never plays).
 */
function fakePlayer(silent: string[] = []) {
  const played: string[] = [];
  const discarded: string[] = [];
  let finishCurrent: ((played: boolean) => void) | null = null;
  const player: ClipPlayer = {
    prepare: async (audio) => `file:///${audio}`,
    play: (path, onMoving) => {
      played.push(path);
      if (silent.includes(path)) return Promise.resolve(false);
      onMoving();
      return new Promise<boolean>((resolve) => {
        finishCurrent = resolve;
      });
    },
    stop: () => {
      const finish = finishCurrent;
      finishCurrent = null;
      finish?.(true);
    },
    discard: (path) => discarded.push(path),
  };
  const endClip = async () => {
    const finish = finishCurrent;
    finishCurrent = null;
    finish?.(true);
    await flush();
  };
  return { player, played, discarded, endClip };
}

async function flush(): Promise<void> {
  for (let i = 0; i < 6; i += 1) await Promise.resolve();
}

function handlers() {
  return { onClipStarted: jest.fn(), onPlayingChange: jest.fn(), onDrained: jest.fn() };
}

describe("livePlayback", () => {
  it("plays a turn's clips in order, whatever order they land in", async () => {
    const fake = fakePlayer();
    const on = handlers();
    const queue = createLivePlayback(on, fake.player);
    queue.enqueue("t1", 1, "b", "audio/mpeg", []);
    await flush();
    // Clip 1 waits for clip 0.
    expect(fake.played).toEqual([]);
    queue.enqueue("t1", 0, "a", "audio/mpeg", []);
    await flush();
    expect(fake.played).toEqual(["file:///a"]);
    expect(on.onClipStarted).toHaveBeenCalledWith("t1", true);
    await fake.endClip();
    expect(fake.played).toEqual(["file:///a", "file:///b"]);
    expect(on.onClipStarted).toHaveBeenLastCalledWith("t1", false);
    // Each clip's file goes once played.
    await fake.endClip();
    expect(fake.discarded).toEqual(["file:///a", "file:///b"]);
  });

  it("says no clip started, and keeps the face still, for a clip that never played", async () => {
    const fake = fakePlayer(["file:///a"]);
    const on = handlers();
    const queue = createLivePlayback(on, fake.player);
    queue.enqueue("t1", 0, "a", "audio/mpeg", []);
    queue.enqueue("t1", 1, "b", "audio/mpeg", []);
    await flush();
    // Clip 0 never moved: clip 1 is the first heard.
    expect(fake.played).toEqual(["file:///a", "file:///b"]);
    expect(on.onClipStarted.mock.calls).toEqual([["t1", true]]);
    expect(on.onPlayingChange.mock.calls).toEqual([[true]]);
  });

  it("drains once the turn has ended and its last clip has played", async () => {
    const fake = fakePlayer();
    const on = handlers();
    const queue = createLivePlayback(on, fake.player);
    queue.enqueue("t1", 0, "a", "audio/mpeg", []);
    await flush();
    queue.finishTurn("t1");
    expect(on.onDrained).not.toHaveBeenCalled();
    await fake.endClip();
    expect(on.onDrained).toHaveBeenCalledWith("t1");
    expect(on.onPlayingChange).toHaveBeenLastCalledWith(false);
  });

  it("skips a clip that never came once the turn has ended", async () => {
    const fake = fakePlayer();
    const queue = createLivePlayback(handlers(), fake.player);
    queue.enqueue("t1", 2, "c", "audio/mpeg", []);
    queue.finishTurn("t1");
    await flush();
    expect(fake.played).toEqual(["file:///c"]);
  });

  it("drains at once a turn that had no voice", () => {
    const on = handlers();
    createLivePlayback(on, fakePlayer().player).finishTurn("t9");
    expect(on.onDrained).toHaveBeenCalledWith("t9");
  });

  it("stops the clip and drops the rest on stop, playing nothing more of that turn", async () => {
    const fake = fakePlayer();
    const on = handlers();
    const queue = createLivePlayback(on, fake.player);
    queue.enqueue("t1", 0, "a", "audio/mpeg", []);
    queue.enqueue("t1", 1, "b", "audio/mpeg", []);
    await flush();
    queue.stop();
    await flush();
    expect(fake.played).toEqual(["file:///a"]);
    expect(fake.discarded).toContain("file:///b");
    expect(on.onPlayingChange).toHaveBeenLastCalledWith(false);
    expect(on.onDrained).not.toHaveBeenCalled();
  });

  it("starts a new turn's voice cleanly after a stop", async () => {
    const fake = fakePlayer();
    const queue = createLivePlayback(handlers(), fake.player);
    queue.enqueue("t1", 0, "a", "audio/mpeg", []);
    await flush();
    queue.stop();
    queue.enqueue("t2", 0, "z", "audio/mpeg", []);
    await flush();
    expect(fake.played).toEqual(["file:///a", "file:///z"]);
  });

  it("never plays an old turn's clip over a new turn's", async () => {
    const fake = fakePlayer();
    const queue = createLivePlayback(handlers(), fake.player);
    queue.enqueue("t1", 0, "a", "audio/mpeg", []);
    queue.enqueue("t1", 1, "b", "audio/mpeg", []);
    await flush();
    queue.enqueue("t2", 0, "z", "audio/mpeg", []);
    await flush();
    expect(fake.played).toEqual(["file:///a", "file:///z"]);
  });
});

it("discards a rejected clip and drains the remaining queue", async () => {
  const fake = fakePlayer();
  const on = handlers();
  jest.spyOn(fake.player, "play").mockRejectedValueOnce(new Error("native play"));
  const queue = createLivePlayback(on, fake.player);
  queue.enqueue("t", 0, "failed", "audio/mpeg", []);
  queue.enqueue("t", 1, "next", "audio/mpeg", []);
  queue.finishTurn("t");
  await flush();
  expect(fake.played).toEqual(["file:///next"]);
  await fake.endClip();
  expect(fake.discarded).toEqual(["file:///failed", "file:///next"]);
  expect(on.onDrained).toHaveBeenCalledTimes(1);
  expect(on.onPlayingChange).toHaveBeenLastCalledWith(false);
});
