import React from "react";
import { Pressable, Text } from "react-native";
import { act, fireEvent, render } from "@testing-library/react-native";

import { AccountSessionContext } from "@/contexts/accountSession";
import { resetComposerDraftsForAccount } from "@/features/chat/model/composerDraftReset";
import { isPadMathDraft, notePadMathDraft } from "@/features/chat/model/padMathDrafts";
import {
  ComposerDraftProvider,
  useComposerDraftApi,
  useComposerDraftValueOptional,
} from "@/features/chat/context/ComposerDraftContext";

// The account's drafts file, in memory: thread key -> text, by account.
const mockStored = new Map<string, Map<string, string>>();
const mockWrites: [string, Record<string, string>][] = [];
// What the last write was told is maths.
let mockIsMath: (text: string) => boolean = () => false;
jest.mock("@/features/chat/model/composerDraftFile", () => ({
  readComposerDrafts: jest.fn(async (owner: string) => new Map(mockStored.get(owner) ?? [])),
  writeComposerDrafts: jest.fn(async (owner: string, drafts: Map<string, string>, isMath: (text: string) => boolean) => {
    mockIsMath = isMath;
    const kept = new Map([...drafts].filter(([, text]) => text.trim()));
    mockStored.set(owner, kept);
    mockWrites.push([owner, Object.fromEntries(kept)]);
  }),
}));
const mockAppState: ((state: string) => void)[] = [];
jest.mock("@/lib/foregroundRefresh", () => ({
  onAppStateChange: (listener: (state: string) => void) => {
    mockAppState.push(listener);
    return () => undefined;
  },
}));

/** An access token for `sub` (only its claims are read, to name the account). */
function tokenFor(sub: string): string {
  return `h.${btoa(JSON.stringify({ sub })).replace(/=+$/, "")}.s`;
}

function Probe() {
  const draft = useComposerDraftValueOptional();
  const { setInput, typeInput, switchThread, release } = useComposerDraftApi();
  return (
    <>
      <Text testID="draft">{draft?.input ?? ""}</Text>
      <Pressable testID="type" onPress={() => typeInput("Plan a weekend in Rome")} />
      <Pressable testID="send" onPress={() => setInput("")} />
      <Pressable testID="to-chat-1" onPress={() => switchThread("chat-1")} />
      <Pressable testID="release-sent" onPress={() => release("sent")} />
    </>
  );
}

function App({ account = "user-1:1" }: { account?: string | null }) {
  const session = React.useMemo(
    () => ({ account, getToken: () => (account ? tokenFor(account.split(":")[0]!) : null) }),
    [account],
  );
  return (
    <AccountSessionContext.Provider value={session}>
      <ComposerDraftProvider>
        <Probe />
      </ComposerDraftProvider>
    </AccountSessionContext.Provider>
  );
}

beforeEach(() => {
  jest.useFakeTimers();
  mockStored.clear();
  mockWrites.length = 0;
  mockAppState.length = 0;
});
afterEach(() => jest.useRealTimers());

const settle = () => act(async () => { await Promise.resolve(); await Promise.resolve(); });

// A session the server ended keeps the drafts file for the same account's return: neither the
// emptied composer nor the chat screen leaving writes over it.
it("writes nothing over the drafts once the session ends, the field emptied and the screen gone", async () => {
  mockStored.set("user-1", new Map([["new", "Plan a weekend"], ["chat-1", "and the hotel?"]]));
  const view = await render(<App />);
  await settle();
  await act(async () => { resetComposerDraftsForAccount(); });
  expect(view.getByTestId("draft").props.children).toBe("");
  await act(async () => { jest.advanceTimersByTime(1_000); });
  await view.unmount();
  await settle();
  expect(mockWrites.every(([, drafts]) => Object.keys(drafts).length === 2)).toBe(true);
  expect(Object.fromEntries(mockStored.get("user-1")!)).toEqual({ new: "Plan a weekend", "chat-1": "and the hotel?" });
});

// Account A's session was ended by the server and its drafts kept; account B signs in and leaves
// without typing. Its empty save deleted A's file: it writes nothing.
it("writes nothing for an account that found no drafts and typed none", async () => {
  mockStored.set("user-1", new Map([["new", "Plan a weekend"]]));
  const view = await render(<App account="user-2:1" />);
  await settle();
  // Opening a chat saves the threads: still nothing of this account's to keep.
  await fireEvent.press(view.getByTestId("to-chat-1"));
  await act(async () => { jest.advanceTimersByTime(2_000); });
  await act(async () => { mockAppState.forEach((listener) => listener("background")); });
  await view.unmount();
  await settle();
  expect(mockWrites.filter(([owner]) => owner === "user-2")).toEqual([]);
});

// Once this account wrote a draft, emptying it writes: the file is its own.
it("writes an emptied draft once this account's file held one", async () => {
  const view = await render(<App account="user-2:1" />);
  await settle();
  await fireEvent.press(view.getByTestId("type"));
  await act(async () => { jest.advanceTimersByTime(2_000); });
  await fireEvent.press(view.getByTestId("send"));
  await settle();
  expect(mockWrites.filter(([owner]) => owner === "user-2").at(-1)).toEqual(["user-2", {}]);
});

// A save under way when the session ends: the reset forgets the maths marks before the file
// module answers, and the write must still know which drafts were maths, read as it began.
it("writes a maths draft as maths when the session ends while its save is under way", async () => {
  const view = await render(<App />);
  await settle();
  await fireEvent.press(view.getByTestId("type"));
  notePadMathDraft("Plan a weekend in Rome");
  await act(async () => {
    jest.advanceTimersByTime(1_000);
    resetComposerDraftsForAccount();
  });
  await settle();
  expect(isPadMathDraft("Plan a weekend in Rome")).toBe(false);
  expect(mockIsMath("Plan a weekend in Rome")).toBe(true);
  await view.unmount();
});

it("does not restore math marks from a draft read completed after sign-out", async () => {
  const { readComposerDrafts } = jest.requireMock<{ readComposerDrafts: jest.Mock }>("@/features/chat/model/composerDraftFile");
  const formula = "$x^{42}$";
  let finish!: () => void;
  readComposerDrafts.mockImplementationOnce((_owner: string, _restore: unknown, mark: (text: string) => void) =>
    new Promise((resolve) => {
      finish = () => { mark(formula); resolve(new Map([["new", formula]])); };
    }));
  const view = await render(<App />);
  await settle();
  await act(async () => { resetComposerDraftsForAccount(); });
  await view.unmount();
  await act(async () => { finish(); });
  await settle();
  expect(isPadMathDraft(formula)).toBe(false);
});

// The session ends and the file's read lands before the composer re-renders signed out (the chat
// still mounted): the ended account's drafts and marks must not come back into the emptied composer.
it("puts nothing back from a draft read that lands after the session ended, the chat still open", async () => {
  const { readComposerDrafts } = jest.requireMock<{ readComposerDrafts: jest.Mock }>("@/features/chat/model/composerDraftFile");
  const formula = "$x^{43}$";
  let finish!: () => void;
  readComposerDrafts.mockImplementationOnce((_owner: string, _restore: unknown, mark: (text: string) => void) =>
    new Promise((resolve) => {
      finish = () => { mark(formula); resolve(new Map([["new", formula]])); };
    }));
  const view = await render(<App />);
  await settle();
  await act(async () => { resetComposerDraftsForAccount(); });
  await act(async () => { finish(); });
  await settle();
  expect(view.getByTestId("draft").props.children).toBe("");
  expect(isPadMathDraft(formula)).toBe(false);
  expect(mockWrites).toEqual([]);
  await view.unmount();
});

// A session's end lets go of the file: typing not yet saved is not written after it, nor is the
// emptied field (a chosen sign-out deletes the file itself).
it("writes nothing after the session ends, typing not yet saved included", async () => {
  mockStored.set("user-1", new Map([["new", "earlier"]]));
  const view = await render(<App />);
  await settle();
  await fireEvent.press(view.getByTestId("type"));
  await act(async () => { resetComposerDraftsForAccount(); });
  await view.unmount();
  await settle();
  expect(mockWrites).toEqual([]);
});

// The phone closing the app in the background took every unsent draft with it.
it("puts back the draft the last run left, for the chat it was typed in", async () => {
  mockStored.set("user-1", new Map([["new", "Plan a weekend"], ["chat-1", "and the hotel?"]]));
  const view = await render(<App />);
  await settle();
  expect(view.getByTestId("draft").props.children).toBe("Plan a weekend");

  await fireEvent.press(view.getByTestId("to-chat-1"));
  expect(view.getByTestId("draft").props.children).toBe("and the hotel?");
});

it("writes what is typed once typing settles, and at once when the app leaves the screen", async () => {
  const view = await render(<App />);
  await settle();
  await fireEvent.press(view.getByTestId("type"));
  expect(mockWrites).toEqual([]);
  await act(async () => { jest.advanceTimersByTime(1_000); });
  await settle();
  expect(mockStored.get("user-1")?.get("new")).toBe("Plan a weekend in Rome");

  mockWrites.length = 0;
  await fireEvent.press(view.getByTestId("to-chat-1"));
  await act(async () => { mockAppState.forEach((listener) => listener("background")); });
  await settle();
  expect(mockWrites.at(-1)).toEqual(["user-1", { new: "Plan a weekend in Rome" }]);
});

it("retries a failed draft on background and skips subsequent unchanged saves", async () => {
  const view = await render(<App />);
  await settle();
  const file = jest.requireMock("@/features/chat/model/composerDraftFile");
  file.writeComposerDrafts.mockImplementationOnce(async (
    _owner: string, _drafts: Map<string, string>, _isMath: unknown, _outgoing: unknown[], onFailure?: () => void,
  ) => onFailure?.());
  await fireEvent.press(view.getByTestId("type"));
  await act(async () => { jest.advanceTimersByTime(1_000); });
  await settle();
  expect(mockStored.has("user-1")).toBe(false);
  for (const state of ["inactive", "background"]) {
    await act(async () => { mockAppState.forEach((listener) => listener(state)); });
    await settle();
  }
  expect(mockWrites).toEqual([["user-1", { new: "Plan a weekend in Rome" }]]);
});

it("drops a draft once it is sent, without waiting", async () => {
  mockStored.set("user-1", new Map([["new", "Plan a weekend"]]));
  const view = await render(<App />);
  await settle();
  await fireEvent.press(view.getByTestId("send"));
  await settle();
  expect(mockStored.get("user-1")?.size).toBe(0);
});

it("keeps both the offline queue and newer typing when the file read lands late", async () => {
  const file = jest.requireMock("@/features/chat/model/composerDraftFile");
  let land!: () => void;
  file.readComposerDrafts.mockImplementationOnce((_owner: string, restore: (item: unknown) => void) =>
    new Promise((resolve) => {
      land = () => {
        restore({ id: "wait", key: "new", text: "Previous question" });
        resolve(new Map([["new", "obsolete draft"]]));
      };
    }));
  const view = await render(<App />);
  await fireEvent.press(view.getByTestId("type"));
  await act(async () => land());
  const combined = "Previous question\n\nPlan a weekend in Rome";
  expect(view.getByTestId("draft").props.children).toBe(combined);
  await act(async () => { mockAppState.forEach((listener) => listener("background")); });
  await settle();
  expect(mockStored.get("user-1")?.get("new")).toBe(combined);
});

// A file holding only a message already sent (no drafts) still holds something: once that send
// is settled, the file is written without it, or the next launch restored it as pending again
//.
it("writes the file again once a sent message it held alone is settled", async () => {
  const file = jest.requireMock("@/features/chat/model/composerDraftFile");
  file.readComposerDrafts.mockImplementationOnce(async (_owner: string, restore: (item: unknown) => void) => {
    restore({ id: "sent", key: "new", text: "Plan a weekend", dispatched: true });
    return new Map();
  });
  const view = await render(<App />);
  await settle();
  expect(mockWrites).toEqual([]);
  await fireEvent.press(view.getByTestId("release-sent"));
  await settle();
  expect(mockWrites).toEqual([["user-1", {}]]);
});

// The file is read just after launch: a draft typed and sent (emptied) before it landed came back.
it("never brings back a draft this run emptied before the file was read", async () => {
  mockStored.set("user-1", new Map([["new", "Plan a weekend"]]));
  const { readComposerDrafts } = jest.requireMock("@/features/chat/model/composerDraftFile") as {
    readComposerDrafts: jest.Mock;
  };
  let land!: () => void;
  readComposerDrafts.mockImplementationOnce((owner: string) => new Promise((resolve) => {
    land = () => resolve(new Map(mockStored.get(owner) ?? []));
  }));
  const view = await render(<App />);
  await fireEvent.press(view.getByTestId("type"));
  await fireEvent.press(view.getByTestId("send"));
  await act(async () => { land(); });
  await settle();
  expect(view.getByTestId("draft").props.children).toBe("");
  await act(async () => { mockAppState.forEach((listener) => listener("background")); });
  await settle();
  expect(mockWrites.at(-1)).toEqual(["user-1", {}]);
});

it("reads and writes nothing while no one is signed in", async () => {
  mockStored.set("user-1", new Map([["new", "Plan a weekend"]]));
  const view = await render(<App account={null} />);
  await settle();
  await fireEvent.press(view.getByTestId("type"));
  await act(async () => { jest.advanceTimersByTime(1_000); });
  expect(view.getByTestId("draft").props.children).toBe("Plan a weekend in Rome");
  expect(mockWrites).toEqual([]);
});
