const mockFiles = new Map<string, { text: string; modified: number }>();
let mockNow = 1_000_000;

jest.mock("expo-file-system/legacy", () => ({
  cacheDirectory: "file:///cache/",
  getInfoAsync: async (path: string) => {
    // A folder exists while it holds a file.
    if (path.endsWith("/")) return { exists: [...mockFiles.keys()].some((name) => name.startsWith(path)) };
    const file = mockFiles.get(path);
    return file ? { exists: true, modificationTime: file.modified / 1000 } : { exists: false };
  },
  readAsStringAsync: async (path: string) => {
    const file = mockFiles.get(path);
    if (!file) throw new Error("missing");
    return file.text;
  },
  writeAsStringAsync: async (path: string, text: string) => { mockFiles.set(path, { text, modified: mockNow }); },
  deleteAsync: async (path: string) => {
    for (const name of [...mockFiles.keys()]) if (name === path || name.startsWith(path)) mockFiles.delete(name);
  },
  makeDirectoryAsync: async () => {},
  readDirectoryAsync: async (dir: string) =>
    [...mockFiles.keys()].filter((name) => name.startsWith(dir)).map((name) => name.slice(dir.length)),
}));

import {
  clearHeldValidators,
  readHeldValidator,
  sweepHeldValidators,
  writeHeldValidator,
} from "@/lib/api/validatorFiles";

const settle = () => readHeldValidator("nobody", "/settle");

beforeEach(async () => {
  await clearHeldValidators();
  mockFiles.clear();
  mockNow = 1_000_000;
});

it("keeps a body with its ETag for the account and path that read it", async () => {
  writeHeldValidator("ann", "/todos/page", { etag: 'W/"one"', data: { items: [1] } });
  await expect(readHeldValidator("ann", "/todos/page")).resolves.toEqual({ etag: 'W/"one"', data: { items: [1] } });
  await expect(readHeldValidator("bo", "/todos/page")).resolves.toBeNull();
  await expect(readHeldValidator("ann", "/chats")).resolves.toBeNull();
});

it("forgets a path the server sent no ETag for", async () => {
  writeHeldValidator("ann", "/chats", { etag: 'W/"one"', data: [] });
  writeHeldValidator("ann", "/chats", null);
  await expect(readHeldValidator("ann", "/chats")).resolves.toBeNull();
});

it("drops every account's bodies at sign-out, and a write queued before it", async () => {
  writeHeldValidator("ann", "/chats", { etag: 'W/"one"', data: [] });
  const cleared = clearHeldValidators();
  writeHeldValidator("ann", "/todos/page", { etag: 'W/"two"', data: [] });
  await cleared;
  await settle();
  await expect(readHeldValidator("ann", "/chats")).resolves.toBeNull();
  // A write asked for after the sign-out is the next account's, and lands.
  await expect(readHeldValidator("ann", "/todos/page")).resolves.toEqual({ etag: 'W/"two"', data: [] });
});

it("keeps the newest sixty paths, none older than thirty days", async () => {
  for (let n = 0; n < 62; n += 1) {
    mockNow = 1_000_000 + n * 1_000;
    writeHeldValidator("ann", `/chats/${n}/messages`, { etag: `W/"${n}"`, data: [] });
    await settle();
  }
  await sweepHeldValidators(mockNow);
  await expect(readHeldValidator("ann", "/chats/0/messages")).resolves.toBeNull();
  await expect(readHeldValidator("ann", "/chats/1/messages")).resolves.toBeNull();
  await expect(readHeldValidator("ann", "/chats/2/messages")).resolves.not.toBeNull();
  await sweepHeldValidators(mockNow + 31 * 24 * 60 * 60_000);
  await expect(readHeldValidator("ann", "/chats/61/messages")).resolves.toBeNull();
});
