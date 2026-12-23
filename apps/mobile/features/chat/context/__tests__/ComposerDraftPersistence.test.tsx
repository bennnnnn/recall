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
// The drafts each write kept as maths, by key, and the waiting messages it read as maths.
const mockMath: string[][] = [];
const mockMathSending: string[][] = [];
jest.mock("@/features/chat/model/composerDraftFile", () => ({
  readComposerDrafts: jest.fn(async (owner: string) => new Map(mockStored.get(owner) ?? [])),
  writeComposerDrafts: jest.fn(async (
    owner: string, drafts: Map<string, string>, isMath: (text: string) => boolean, outgoing: { id: string; text: string }[] = [],
  ) => {
    mockMathSending.push(outgoing.filter((item) => isMath(item.text)).map((item) => item.id));
    const kept = new Map([...drafts].filter(([, text]) => text.trim()));
    mockStored.set(owner, kept);
    mockWrites.push([owner, Object.fromEntries(kept)]);
    mockMath.push([...kept].filter(([, text]) => isMath(text)).map(([key]) => key));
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
  const { setInput, typeInput, switchThread, release, remember } = useComposerDraftApi();
  return (
    <>
      <Text testID="draft">{draft?.input ?? ""}</Text>
      <Pressable testID="type" onPress={() => typeInput("Plan a weekend in Rome")} />
      <Pressable testID="send" onPress={() => setInput("")} />
      <Pressable testID="to-chat-1" onPress={() => switchThread("chat-1")} />
      <Pressable testID="release-sent" onPress={() => release("sent")} />
      <Pressable testID="queue-math" onPress={() => void remember({ id: "m1", key: "new", text: "$x^2$" })} />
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
  mockMath.length = 0;
  mockMathSending.length = 0;
  mockAppState.length = 0;
});
afterEach(() => jest.useRealTimers());

const settle = () => act(async () => { await Promise.resolve(); await Promise.resolve(); });

// A session the server ended keeps the drafts file for the same account's return: neither the
// emptied composer nor the chat screen leaving writes over it (review of #3197).
it("writes nothing over the drafts once the session ends, the field emptied and the screen gone", async () => {
  mockStored.set("user-1", new Map([["new", "Plan a weekend"], ["chat-1", "and the hotel?"]]));
  const view = await render(<App />);
  await settle();
  await act(async () => { resetComposerDraftsForAccount({ keep: true }); });
  expect(view.getByTestId("draft").props.children).toBe("");
  await act(async () => { jest.advanceTimersByTime(1_000); });
  await view.unmount();
  await settle();
  expect(mockWrites.every(([, drafts]) => Object.keys(drafts).length === 2)).toBe(true);
  expect(Object.fromEntries(mockStored.get("user-1")!)).toEqual({ new: "Plan a weekend", "chat-1": "and the hotel?" });
});

// Account A's session was ended by the server and its drafts kept; account B signs in and leaves
// without typing. Its empty save deleted A's file (review of #3197): it writes nothing.
it("writes nothing for an account that found no drafts and typed none", async () => {
  mockStored.set("user-1", new Map([["new", "Plan a weekend"]]));
  const view = await render(<App account="user-2:1" />);
  await settle();
  // Opening a chat saves the threads (review of #3197): still nothing of this account's to keep.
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

// Typed, then the session ended before typing settled: the last words are kept for the return.
it("writes what was typed since the last save before letting the file go", async () => {
  const view = await render(<App />);
  await settle();
  await fireEvent.press(view.getByTestId("type"));
  await act(async () => { resetComposerDraftsForAccount({ keep: true }); });
  await view.unmount();
  await settle();
  expect(Object.fromEntries(mockStored.get("user-1")!)).toEqual({ new: "Plan a weekend in Rome" });
});

// A cached launch: the user typed while the file was still being read, and the server refused
// the session before the read came back. The save was skipped (the file not yet read) and the
// words were gone on the same account's return (review of #3197). The file is read, joined to the
// typing as a load would, and written.
it("waits for a detached pre-load save across a same-account remount and keeps math", async () => {
  const { readComposerDrafts } = jest.requireMock<{ readComposerDrafts: jest.Mock }>("@/features/chat/model/composerDraftFile");
  let finish!: () => void;
  const pending = new Promise<Map<string, string>>((resolve) => { finish = () => resolve(new Map()); });
  readComposerDrafts.mockReturnValueOnce(pending).mockReturnValueOnce(pending);
  const view = await render(<App />);
  await settle();
  await fireEvent.press(view.getByTestId("type"));
  notePadMathDraft("Plan a weekend in Rome");
  await act(async () => { resetComposerDraftsForAccount({ keep: true }); });
  await view.unmount();
  const next = await render(<App account="user-1:2" />);
  await settle();
  await act(async () => { finish(); });
  await settle();
  expect(mockMath.at(-1)).toEqual(["new"]);
  expect(next.getByTestId("draft").props.children).toBe("Plan a weekend in Rome");
  await next.unmount();
});

it("does not restore math marks from a draft read completed after sign-out", async () => {
  const { readComposerDrafts } = jest.requireMock<{ readComposerDrafts: jest.Mock }>("@/features/chat/model/composerDraftFile");
  const formula = "$x^{42}$";
  let finish!: () => void;
  readComposerDrafts.mockImplementationOnce((_owner: string, _restore: unknown, mark = notePadMathDraft) =>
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

it("keeps what was typed before the file was read when the session ends then", async () => {
  mockStored.set("user-1", new Map([["chat-1", "and the hotel?"]]));
  const { readComposerDrafts } = jest.requireMock<{ readComposerDrafts: jest.Mock }>("@/features/chat/model/composerDraftFile");
  let read!: () => void;
  readComposerDrafts.mockImplementationOnce((owner: string) => new Promise((resolve) => {
    read = () => resolve(new Map(mockStored.get(owner) ?? []));
  }));
  const view = await render(<App />);
  await settle();
  await fireEvent.press(view.getByTestId("type"));
  await act(async () => { resetComposerDraftsForAccount({ keep: true }); });
  await view.unmount();
  await act(async () => { read(); });
  await settle();
  await settle();
  expect(Object.fromEntries(mockStored.get("user-1")!)).toEqual({
    "chat-1": "and the hotel?", new: "Plan a weekend in Rome",
  });
});

// A maths message left waiting by the last run, and newer typing in the same chat: they come back
// joined, and the joined text had no maths mark, so it showed raw LaTeX (review of #3197).
it("keeps the maths mark of a waiting maths message joined to newer typing", async () => {
  const waiting = "$\\frac{5}{3}$";
  notePadMathDraft(waiting);
  const { readComposerDrafts } = jest.requireMock<{ readComposerDrafts: jest.Mock }>("@/features/chat/model/composerDraftFile");
  let read!: () => void;
  readComposerDrafts.mockImplementationOnce((_owner: string, restore: (item: object) => void) => new Promise((resolve) => {
    read = () => {
      restore({ id: "m1", key: "new", text: waiting });
      resolve(new Map());
    };
  }));
  const view = await render(<App />);
  await settle();
  await fireEvent.press(view.getByTestId("type"));
  await act(async () => { read(); });
  await settle();
  const joined = view.getByTestId("draft").props.children as string;
  expect(joined).toContain(waiting);
  expect(joined).toContain("Plan a weekend in Rome");
  expect(isPadMathDraft(joined)).toBe(true);
  await view.unmount();
});

// A maths draft, the session ended before typing settled: the reset forgets the maths marks, and
// the last save wrote the draft as plain text (review of #3197). It is kept as maths.
it("keeps a maths draft as maths in the last save before letting the file go", async () => {
  const view = await render(<App />);
  await settle();
  await fireEvent.press(view.getByTestId("type"));
  notePadMathDraft("Plan a weekend in Rome");
  await act(async () => { resetComposerDraftsForAccount({ keep: true }); });
  await view.unmount();
  await settle();
  expect(mockMath.at(-1)).toEqual(["new"]);
});

// A maths message waiting to send is the composer's only copy of it once the field emptied: the
// writer reads it as maths too, so it comes back drawn (review of #3197).
it("writes a maths message waiting to send as maths", async () => {
  const view = await render(<App />);
  await settle();
  notePadMathDraft("$x^2$");
  await fireEvent.press(view.getByTestId("queue-math"));
  await settle();
  expect(mockMathSending.at(-1)).toEqual(["m1"]);
  await view.unmount();
});

// A sign-out the user chose deletes the file: nothing is written back after it. The file held a
// draft, so a save still holding it would write the emptied field (review of #3197).
it("writes nothing on a reset that does not keep the drafts", async () => {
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
// (review of #3197).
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
