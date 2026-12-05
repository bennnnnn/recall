const mockFiles = new Map<string, { text: string; modified: number }>();
let mockNow = 1_000_000;
let mockDeleteFails = false;
jest.mock("@/lib/sentry", () => ({ reportFailure: jest.fn() }));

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
    if (mockDeleteFails && path.endsWith("/")) throw new Error("busy");
    for (const name of [...mockFiles.keys()]) if (name === path || name.startsWith(path)) mockFiles.delete(name);
  },
  makeDirectoryAsync: async () => {},
  readDirectoryAsync: async (dir: string) =>
    [...mockFiles.keys()].filter((name) => name.startsWith(dir)).map((name) => name.slice(dir.length)),
}));

import {
  clearHeldValidators,
  deletesSoFar,
  readHeldValidator,
  sweepHeldValidators,
  writeHeldValidator,
} from "@/lib/api/validatorFiles";
import { emitAppEvent } from "@/lib/appEvents";

const chatPage = (n: number) => `/chats/00000000-0000-4000-8100-${String(n).padStart(12, "0")}/messages?limit=40`;

const settle = () => readHeldValidator("nobody", "/settle");

beforeEach(async () => {
  mockDeleteFails = false;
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
    writeHeldValidator("ann", chatPage(n), { etag: `W/"${n}"`, data: [] });
    await readHeldValidator("ann", chatPage(n));
  }
  await sweepHeldValidators(mockNow);
  await expect(readHeldValidator("ann", chatPage(0))).resolves.toBeNull();
  await expect(readHeldValidator("ann", chatPage(1))).resolves.toBeNull();
  await expect(readHeldValidator("ann", chatPage(2))).resolves.not.toBeNull();
  await sweepHeldValidators(mockNow + 31 * 24 * 60 * 60_000);
  await expect(readHeldValidator("ann", chatPage(61))).resolves.toBeNull();
});

// Review of the network audit: memory's facts and the signed-in devices were written to disk.
it("keeps only the lists a launch reads again: to-dos, the drawer's chats, a chat's page", async () => {
  for (const path of ["/memories/documents", "/memories", "/auth/sessions", "/auth/me"]) {
    writeHeldValidator("ann", path, { etag: 'W/"one"', data: ["fact"] });
    await expect(readHeldValidator("ann", path)).resolves.toBeNull();
  }
  expect([...mockFiles.keys()]).toEqual([]);
});

it("drops a deleted chat's page, and every file when all chats go", async () => {
  writeHeldValidator("ann", chatPage(1), { etag: 'W/"1"', data: [] });
  writeHeldValidator("ann", chatPage(2), { etag: 'W/"2"', data: [] });
  writeHeldValidator("ann", "/todos/page?limit=200", { etag: 'W/"t"', data: [] });
  emitAppEvent("chatsDeleted", { chatIds: ["00000000-0000-4000-8100-000000000001"] });
  await expect(readHeldValidator("ann", chatPage(1))).resolves.toBeNull();
  await expect(readHeldValidator("ann", chatPage(2))).resolves.not.toBeNull();
  await expect(readHeldValidator("ann", "/todos/page?limit=200")).resolves.not.toBeNull();
  emitAppEvent("chatsDeleted", { chatIds: "all" });
  await expect(readHeldValidator("ann", chatPage(2))).resolves.toBeNull();
});

// Review of #2852: a read out when its chat is deleted wrote the deleted chat's messages back.
it("keeps no page read while its chat was deleted", async () => {
  writeHeldValidator("ann", chatPage(3), { etag: 'W/"3"', data: [] });
  const mark = deletesSoFar();
  emitAppEvent("chatsDeleted", { chatIds: ["00000000-0000-4000-8100-000000000001"] });
  writeHeldValidator("ann", chatPage(1), { etag: 'W/"1"', data: ["deleted"] }, mark);
  writeHeldValidator("ann", chatPage(2), { etag: 'W/"2"', data: [] }, mark);
  await expect(readHeldValidator("ann", chatPage(1))).resolves.toBeNull();
  await expect(readHeldValidator("ann", chatPage(2))).resolves.not.toBeNull();
  // Delete all: no chat's page read before it is kept; the to-do list is.
  const beforeAll = deletesSoFar();
  emitAppEvent("chatsDeleted", { chatIds: "all" });
  writeHeldValidator("ann", chatPage(2), { etag: 'W/"2"', data: [] }, beforeAll);
  writeHeldValidator("ann", "/todos/page?limit=200", { etag: 'W/"t"', data: [] }, beforeAll);
  await expect(readHeldValidator("ann", chatPage(2))).resolves.toBeNull();
  await expect(readHeldValidator("ann", "/todos/page?limit=200")).resolves.not.toBeNull();
  // A page read after the delete is kept.
  writeHeldValidator("ann", chatPage(2), { etag: 'W/"2"', data: [] });
  await expect(readHeldValidator("ann", chatPage(2))).resolves.not.toBeNull();
});

it("lands no write asked for before a sign-out whose delete failed", async () => {
  mockDeleteFails = true;
  writeHeldValidator("ann", "/chats", { etag: 'W/"one"', data: [] });
  await clearHeldValidators();
  await expect(readHeldValidator("ann", "/chats")).resolves.toBeNull();
});
