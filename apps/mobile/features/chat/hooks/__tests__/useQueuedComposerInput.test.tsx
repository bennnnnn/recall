import { act, renderHook } from "@testing-library/react-native";

import { useQueuedComposerInput } from "@/features/chat/hooks/useQueuedComposerInput";
import { holdPushedQuestion } from "@/features/notifications/model/pushedQuestion";

let mockSession = 1;
let mockComposerText = "";
let mockDraftsLoaded = true;
const mockSetInput = jest.fn((next: string | ((current: string) => string)) => {
  mockComposerText = typeof next === "function" ? next(mockComposerText) : next;
});
jest.mock("@/lib/auth/session", () => ({ getSessionGeneration: () => mockSession }));
jest.mock("@/features/chat/context/ComposerDraftContext", () => ({
  useComposerDraftApi: () => ({ setInput: mockSetInput, draftsLoaded: mockDraftsLoaded }),
}));

const CHAT = "0190a1b2-c3d4-7e5f-8a9b-0c1d2e3f4a5b";

function render(composerThread: string, signedIn = true) {
  return renderHook(
    ({ thread }: { thread: string }) =>
      useQueuedComposerInput({ composerThread: thread, signedIn, session: mockSession, replacePendingAttachment: jest.fn() }),
    { initialProps: { thread: composerThread } },
  );
}

beforeEach(() => {
  mockSession += 1;
  mockComposerText = "";
  mockDraftsLoaded = true;
  mockSetInput.mockClear();
});

it("puts a pushed follow-up question in its chat's empty composer, unsent", async () => {
  holdPushedQuestion(CHAT, "Is there a night train?");
  await render(CHAT);
  expect(mockComposerText).toBe("Is there a night train?");
});

it("waits for its chat to open", async () => {
  holdPushedQuestion(CHAT, "Is there a night train?");
  const hook = await render("new");
  expect(mockSetInput).not.toHaveBeenCalled();
  await act(async () => hook.rerender({ thread: CHAT }));
  expect(mockComposerText).toBe("Is there a night train?");
});

it("takes a question that arrives while the chat is open", async () => {
  await render(CHAT);
  await act(async () => holdPushedQuestion(CHAT, "And buses?"));
  expect(mockComposerText).toBe("And buses?");
});

it("leaves a draft the user typed as it is", async () => {
  mockComposerText = "my own words";
  holdPushedQuestion(CHAT, "Is there a night train?");
  await render(CHAT);
  expect(mockComposerText).toBe("my own words");
});

it("never hands another account the question", async () => {
  holdPushedQuestion(CHAT, "Is there a night train?");
  mockSession += 1;
  await render(CHAT);
  expect(mockComposerText).toBe("");
});

// A push tapped on a cold start: the chat's draft from the last run is read first, and kept.
it("waits for the saved drafts before it puts the question in", async () => {
  mockDraftsLoaded = false;
  holdPushedQuestion(CHAT, "Is there a night train?");
  const hook = await render(CHAT);
  expect(mockSetInput).not.toHaveBeenCalled();
  mockComposerText = "my draft from yesterday";
  mockDraftsLoaded = true;
  await act(async () => hook.rerender({ thread: CHAT }));
  expect(mockComposerText).toBe("my draft from yesterday");
});
