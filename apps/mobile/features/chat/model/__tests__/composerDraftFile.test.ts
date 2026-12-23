import { trackFinalDraftSave } from "@/features/chat/model/composerDraftReset";
import {
  clearSavedComposerDrafts,
  readComposerDrafts,
  writeComposerDrafts,
} from "@/features/chat/model/composerDraftFile";
import { forgetPadMathDrafts, isPadMathDraft } from "@/features/chat/model/padMathDrafts";

/** A writer that read no draft as maths. */
const noMath = () => false;

const mockFiles = new Map<string, string>();
jest.mock("react-native", () => ({ Platform: { OS: "android" } }));
jest.mock("expo-file-system/legacy", () => ({
  documentDirectory: "/mock-docs/",
  cacheDirectory: "/mock-cache/",
  moveAsync: jest.fn(async ({ from, to }: { from: string; to: string }) => {
    mockFiles.set(to, mockFiles.get(from) ?? "");
    mockFiles.delete(from);
  }),
  getInfoAsync: jest.fn(async (path: string) => ({ exists: mockFiles.has(path) })),
  readAsStringAsync: jest.fn(async (path: string) => mockFiles.get(path)),
  writeAsStringAsync: jest.fn(async (path: string, contents: string) => { mockFiles.set(path, contents); }),
  deleteAsync: jest.fn(async (path: string) => { mockFiles.delete(path); }),
}));

const PATH = "/mock-docs/recall-composer-drafts.json";
const CACHE_PATH = "/mock-cache/recall-composer-drafts.json";

beforeEach(() => mockFiles.clear());

it("reports failed writes and deletions to the draft owner while preserving the queue", async () => {
  const failed = jest.fn();
  const fs = jest.requireMock("expo-file-system/legacy");
  const drafts = new Map([["new", "unsent"]]);
  fs.writeAsStringAsync.mockRejectedValueOnce(new Error("storage unavailable"));
  await writeComposerDrafts("user-1", drafts, noMath, [], failed);
  expect(failed).toHaveBeenCalledTimes(1);
  await writeComposerDrafts("user-1", drafts, noMath, [], failed);
  expect((await readComposerDrafts("user-1")).get("new")).toBe("unsent");
  fs.deleteAsync.mockRejectedValueOnce(new Error("cannot delete"));
  await writeComposerDrafts("user-1", new Map(), noMath, [], failed);
  expect(failed).toHaveBeenCalledTimes(2);
  await writeComposerDrafts("user-1", new Map(), noMath, [], failed);
  expect(mockFiles.has(PATH)).toBe(false);
});

it("reads back each chat's draft this account wrote, and leaves out empty ones", async () => {
  await writeComposerDrafts("user-1", new Map([["new", "Plan a trip"], ["chat-1", "  "], ["chat-2", "and the second"]]), noMath);
  const drafts = await readComposerDrafts("user-1");
  expect([...drafts]).toEqual([["new", "Plan a trip"], ["chat-2", "and the second"]]);
});

// A math draft saved as the app closed came back as `$\frac{5}{3}$` in the field.
it("marks back as maths the drafts the file says the math keyboard wrote, and only those", async () => {
  mockFiles.set(PATH, JSON.stringify({ user_id: "user-1", drafts: { new: "$x^2$", "chat-1": "The price is $5" }, math: ["new"] }));
  await readComposerDrafts("user-1");
  expect(isPadMathDraft("$x^2$")).toBe(true);
  expect(isPadMathDraft("The price is $5")).toBe(false);
  forgetPadMathDrafts();
});

// A session that ended forgets the marks before its drafts are written: the writer says which
// were maths, read before (review of #3197).
it("marks as maths the drafts the writer says, not the marks held now", async () => {
  await writeComposerDrafts("user-1", new Map([["new", "$x^2$"], ["chat-1", "The price is $5"]]), (text) => text === "$x^2$");
  expect(isPadMathDraft("$x^2$")).toBe(false);
  expect(JSON.parse(mockFiles.get(PATH) ?? "{}").math).toEqual(["new"]);
});

// A maths message queued offline empties the composer: its only copy is the file's waiting
// message, which came back as raw LaTeX after a restart (review of #3197).
it("keeps a waiting message's maths mark, and marks it back as maths", async () => {
  const queued = [{ id: "m1", key: "new", text: "$\\frac{5}{3}$" }, { id: "m2", key: "new", text: "The price is $5" }];
  await writeComposerDrafts("user-1", new Map(), (text) => text === queued[0]!.text, queued);
  forgetPadMathDrafts();
  const restored: string[] = [];
  await readComposerDrafts("user-1", (item) => restored.push(item.text));
  expect(restored).toEqual([queued[0]!.text, "The price is $5"]);
  expect(isPadMathDraft(queued[0]!.text)).toBe(true);
  expect(isPadMathDraft("The price is $5")).toBe(false);
  forgetPadMathDrafts();
});

// The server ended user-1's session and kept its drafts; user-2 signs in and out (review of #3197).
it("leaves another account's kept drafts when this account signs out", async () => {
  await writeComposerDrafts("user-1", new Map([["new", "kept for user-1"]]), noMath);
  await clearSavedComposerDrafts("user-2");
  expect((await readComposerDrafts("user-1")).get("new")).toBe("kept for user-1");
  await clearSavedComposerDrafts("user-1");
  expect(mockFiles.has(PATH)).toBe(false);
});

it("never gives one account another's drafts", async () => {
  await writeComposerDrafts("user-1", new Map([["new", "private"]]), noMath);
  expect((await readComposerDrafts("user-2")).size).toBe(0);
});

it("deletes the file when no draft is left, and on sign-out", async () => {
  await writeComposerDrafts("user-1", new Map([["new", "sent soon"]]), noMath);
  await writeComposerDrafts("user-1", new Map([["new", ""]]), noMath);
  expect(mockFiles.has(PATH)).toBe(false);

  await writeComposerDrafts("user-1", new Map([["new", "kept"]]), noMath);
  await clearSavedComposerDrafts();
  expect(mockFiles.has(PATH)).toBe(false);
});

it("keeps the newest fifty", async () => {
  const many = new Map(Array.from({ length: 60 }, (_, index) => [`chat-${index}`, `draft ${index}`] as const));
  await writeComposerDrafts("user-1", many, noMath);
  const drafts = await readComposerDrafts("user-1");
  expect(drafts.size).toBe(50);
  expect(drafts.has("chat-9")).toBe(false);
  expect(drafts.get("chat-59")).toBe("draft 59");
});

it("preserves all 32,000 characters and keeps outgoing text separate", async () => {
  const pasted = `${"a".repeat(19_999)}😀${"b".repeat(12_000)}`;
  const item = { id: "unique", key: "new", text: "q".repeat(32000), dispatched: true };
  await writeComposerDrafts("user-1", new Map([["new", pasted]]), noMath, [item]);
  const restore = jest.fn();
  await readComposerDrafts("another-account", restore);
  expect(restore).not.toHaveBeenCalled();
  expect((await readComposerDrafts("user-1", restore)).get("new")).toBe(pasted);
  expect(restore).toHaveBeenCalledWith(item);
});

it("reads an unreadable file as no drafts", async () => {
  mockFiles.set(PATH, "{not json");
  expect((await readComposerDrafts("user-1")).size).toBe(0);
});

// The cache directory is purged when storage runs low; the drafts moved to the documents directory.
it("keeps the drafts an earlier version wrote in the cache directory, and moves them", async () => {
  jest.resetModules();
  mockFiles.set(CACHE_PATH, JSON.stringify({ user_id: "user-1", drafts: { new: "before the upgrade" } }));
  const upgraded = await import("@/features/chat/model/composerDraftFile");
  expect([...(await upgraded.readComposerDrafts("user-1"))]).toEqual([["new", "before the upgrade"]]);
  expect(mockFiles.has(CACHE_PATH)).toBe(false);
  expect(mockFiles.has(PATH)).toBe(true);
});

// A run that could not read the old copy wrote its own file; the next run joins the two.
it("joins an earlier version's drafts into this version's file, the newer draft kept per chat", async () => {
  jest.resetModules();
  mockFiles.set(PATH, JSON.stringify({ user_id: "user-1", drafts: { new: "typed after the upgrade" } }));
  mockFiles.set(CACHE_PATH, JSON.stringify({
    user_id: "user-1", drafts: { new: "older", "chat-1": "kept from before" }, math: ["chat-1"],
  }));
  const upgraded = await import("@/features/chat/model/composerDraftFile");
  const drafts = await upgraded.readComposerDrafts("user-1");
  expect(Object.fromEntries(drafts)).toEqual({ new: "typed after the upgrade", "chat-1": "kept from before" });
  expect(mockFiles.has(CACHE_PATH)).toBe(false);

  // Another account's old copy never joins this one's.
  jest.resetModules();
  mockFiles.set(CACHE_PATH, JSON.stringify({ user_id: "user-2", drafts: { new: "theirs" } }));
  const again = await import("@/features/chat/model/composerDraftFile");
  expect((await again.readComposerDrafts("user-1")).get("new")).toBe("typed after the upgrade");
});

it("clears a detached prior save even when the next session signs out before hydration", async () => {
  let finish!: () => void;
  const read = new Promise<void>((resolve) => { finish = resolve; });
  trackFinalDraftSave(read.then(() => writeComposerDrafts("user-1", new Map([["new", "private"]]), noMath)));
  const signingOut = clearSavedComposerDrafts("user-1");
  await new Promise((resolve) => setTimeout(resolve, 0));
  finish();
  await signingOut;
  expect(await readComposerDrafts("user-1")).toEqual(new Map());
});
