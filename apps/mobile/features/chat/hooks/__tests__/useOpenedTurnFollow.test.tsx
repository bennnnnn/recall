import { useLayoutEffect } from "react";
import { act, render } from "@testing-library/react-native";

import { useOpenedTurnFollow } from "@/features/chat/hooks/useOpenedTurnFollow";
import { AccountSessionContext } from "@/contexts/accountSession";
import { beginRestoreCheck } from "@/features/chat/model/turnStatusRead";
import { OPENED_TURN_RECENT_MS } from "@/features/chat/model/turnReconcile";
import type { Message } from "@/lib/api";

jest.mock("@/lib/api", () => ({ api: {} }));

/**
 * The user left a chat mid-reply and came back before the server saved it: the page read
 * ends on their question. Its reply is followed once that read lands and nothing else is
 * under way, never for a row this view wrote itself.
 */
const NOW = Date.parse("2026-12-04T12:00:00Z");
const id = (n: number) => `0190a000-0000-7000-8000-${String(n).padStart(12, "0")}`;
const row = (messageId: string, role: Message["role"], msAgo = 5_000): Message => ({
  id: messageId, role, content: messageId, model: null, created_at: new Date(NOW - msAgo).toISOString(),
});
const earlier = [row(id(1), "user", 600_000), row(id(2), "assistant", 590_000)];
const unanswered = [...earlier, row(id(3), "user")];
const follow = jest.fn();
let noteRead: (chatId: string) => void;

function Probe({ messages, busy = false, chatId = "c1" }: { messages: Message[]; busy?: boolean; chatId?: string | null }) {
  const note = useOpenedTurnFollow({ chatId, messages, busy, follow });
  useLayoutEffect(() => { noteRead = note; });
  return null;
}

beforeEach(() => {
  jest.useFakeTimers();
  jest.setSystemTime(NOW);
  follow.mockClear();
});
afterEach(() => {
  jest.useRealTimers();
});

it("follows the reply once the page read ends on the user's question and the load is over", async () => {
  const view = await render(<Probe messages={unanswered} busy />);
  await act(async () => noteRead("c1"));
  expect(follow).not.toHaveBeenCalled();
  await view.rerender(<Probe messages={unanswered} />);
  expect(follow).toHaveBeenCalledTimes(1);
  expect(follow).toHaveBeenCalledWith(id(3));
});

it("follows nothing without a read: a row this view wrote is its own turn's", async () => {
  await render(<Probe messages={unanswered} />);
  expect(follow).not.toHaveBeenCalled();
});

it.each([
  ["an answered page", [...earlier]],
  ["a question sent long ago", [...earlier, row(id(3), "user", OPENED_TURN_RECENT_MS + 1_000)]],
  ["a bubble that never reached the server", [...earlier, row("local-1", "user")]],
])("follows nothing for %s", async (_label, messages) => {
  await render(<Probe messages={messages} />);
  await act(async () => noteRead("c1"));
  expect(follow).not.toHaveBeenCalled();
});

it("follows nothing for a read of another chat", async () => {
  await render(<Probe messages={unanswered} />);
  await act(async () => noteRead("c2"));
  expect(follow).not.toHaveBeenCalled();
});

it("follows one question once, however often the chat is read", async () => {
  const view = await render(<Probe messages={unanswered} />);
  await act(async () => noteRead("c1"));
  // The follow ran out; a later read (a return from the background) finds the same question.
  await view.rerender(<Probe messages={[...unanswered]} />);
  await act(async () => noteRead("c1"));
  expect(follow).toHaveBeenCalledTimes(1);
  const next = [...unanswered, row(id(4), "assistant"), row(id(5), "user")];
  await view.rerender(<Probe messages={next} />);
  await act(async () => noteRead("c1"));
  expect(follow).toHaveBeenCalledTimes(2);
  expect(follow).toHaveBeenLastCalledWith(id(5));
});

// Review of #2838: the screen keeps this hook across chats, and a second return showed nothing.
it("follows the same question again when its chat opens again after another", async () => {
  const view = await render(<Probe messages={unanswered} />);
  await act(async () => noteRead("c1"));
  expect(follow).toHaveBeenCalledTimes(1);
  await view.rerender(<Probe messages={earlier} chatId="c2" />);
  await act(async () => noteRead("c2"));
  await view.rerender(<Probe messages={unanswered} chatId="c1" />);
  await act(async () => noteRead("c1"));
  expect(follow).toHaveBeenCalledTimes(2);
});

it("follows a question once while its chat stays open", async () => {
  await render(<Probe messages={unanswered} />);
  await act(async () => noteRead("c1"));
  await act(async () => noteRead("c1"));
  expect(follow).toHaveBeenCalledTimes(1);
});

// Review of #3190: a send restored after a restart has its own check while it runs (one
// follower per turn); once that check ends, with no answer, the question is followed here again.
it("leaves a question to its restored send's check while that runs, and follows it after", async () => {
  const session = { account: "a", getToken: () => "t" };
  const asked = [...earlier, { ...row(id(3), "user"), client_message_id: "sent" }];
  const ended = beginRestoreCheck(session, "c1", "sent");
  await render(<AccountSessionContext.Provider value={session}><Probe messages={asked} /></AccountSessionContext.Provider>);
  await act(async () => noteRead("c1"));
  expect(follow).not.toHaveBeenCalled();
  ended();
  await act(async () => noteRead("c1"));
  expect(follow).toHaveBeenCalledTimes(1);
});
