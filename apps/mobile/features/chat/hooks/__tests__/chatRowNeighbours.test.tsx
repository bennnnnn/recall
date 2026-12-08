/**
 * A reply reads its neighbours: the question before it (`priorUserText`) and the message after
 * it (`nextUserText`, which marks a clarify card answered). Each row must read them from the
 * list it is drawn in, also when the whole list changes in one update (another chat opens, an
 * older page arrives, a card's answer is sent), never from the list before it.
 */
import { memo, useMemo, type ReactElement } from "react";
import { act, render } from "@testing-library/react-native";

import { useChatMessageList } from "@/features/chat/hooks/useChatMessageList";
import type { Message } from "@/lib/api";
import { messageListKey } from "@/lib/messageListLayout";

type Neighbours = { prior: string | null; next: string | null };
const mockSeen = new Map<string, Neighbours>();
const mockRowRenders = new Map<string, number>();

jest.mock("@/features/chat/components/MessageBubble", () => ({
  MessageBubble: (props: { message: { id: string }; priorUserText: string | null; nextUserText: string | null }) => {
    mockSeen.set(props.message.id, { prior: props.priorUserText, next: props.nextUserText });
    return null;
  },
}));
jest.mock("@/features/chat/components/MessageRowErrorBoundary", () => ({
  MessageRowErrorBoundary: ({ resetKey, children }: { resetKey: string; children: ReactElement }) => {
    mockRowRenders.set(resetKey, (mockRowRenders.get(resetKey) ?? 0) + 1);
    return children;
  },
}));
jest.mock("@/features/suggestions/components/RelatedPromptLines", () => ({ RelatedPromptLines: () => null }));
jest.mock("@/contexts/AuthContext", () => ({ useAuthOptional: () => null }));

const user = (id: string, content: string): Message =>
  ({ id, role: "user", content, model: null, created_at: "2026-10-01T10:00:00Z" }) as Message;
const reply = (id: string, content = `reply ${id}`): Message =>
  ({ id, role: "assistant", content, model: "free-chat", created_at: "2026-10-01T10:00:01Z" }) as Message;

type RenderItem = (info: { item: Message; index: number }) => ReactElement | null;

/**
 * FlashList v2's cell (`ViewHolder`): drawn in the list's own render, and calling renderItem
 * again only when its item or renderItem changes, never for a new index alone.
 */
const Cell = memo(function Cell({ item, index, renderItem }: { item: Message; index: number; renderItem: RenderItem }) {
  // eslint-disable-next-line react-hooks/exhaustive-deps -- FlashList leaves the index out too
  return useMemo(() => renderItem({ item, index }), [item, renderItem]);
});

type Turn = { messages: Message[]; streaming: boolean; sendingMessageId: string | null };
const noop = () => {};
const noRating = () => false;

function Thread(turn: Turn) {
  const { renderItem } = useChatMessageList({
    ...turn,
    finalizing: false,
    selectedModel: "free-chat",
    highlightedMessageId: null,
    setMenuVisible: noop,
    regenerateResponse: noop,
    handleFeedback: noRating,
  });
  return (
    <>
      {turn.messages.map((item, index) => (
        <Cell key={messageListKey(item)} item={item} index={index} renderItem={renderItem} />
      ))}
    </>
  );
}

const idle = { streaming: false, sendingMessageId: null };

/** What each assistant row was last drawn with. */
function neighbours(messages: Message[]): Record<string, Neighbours> {
  return Object.fromEntries(
    messages.filter((m) => m.role === "assistant").map((m) => [m.id, mockSeen.get(m.id)!]),
  );
}

beforeEach(() => {
  mockSeen.clear();
  mockRowRenders.clear();
});

describe("a row's neighbours after the list changes in one update", () => {
  it("another chat opening reads its own questions and answers, not the last chat's", async () => {
    const chatA = [user("a-u1", "Plan a trip"), reply("a-r1"), user("a-u2", "Budget: low"), reply("a-r2")];
    const chatB = [user("b-u1", "Teach me fractions"), reply("b-r1"), user("b-u2", "Level: beginner"), reply("b-r2")];
    const view = await render(<Thread messages={chatA} {...idle} />);

    await act(async () => view.rerender(<Thread messages={chatB} {...idle} />));

    expect(neighbours(chatB)).toEqual({
      "b-r1": { prior: "Teach me fractions", next: "Level: beginner" },
      "b-r2": { prior: "Level: beginner", next: null },
    });
  });

  it("an older page arriving reads the older rows' own neighbours", async () => {
    const newer = [user("u3", "And decimals?"), reply("r3")];
    const older = [user("u1", "Which size?"), reply("r1"), user("u2", "Size: large"), reply("r2")];
    const view = await render(<Thread messages={newer} {...idle} />);

    await act(async () => view.rerender(<Thread messages={[...older, ...newer]} {...idle} />));

    expect(neighbours([...older, ...newer])).toEqual({
      r1: { prior: "Which size?", next: "Size: large" },
      r2: { prior: "Size: large", next: "And decimals?" },
      r3: { prior: "And decimals?", next: null },
    });
  });

  it("a clarify card's answer, sent from the card, marks it answered in the same update", async () => {
    const card = reply("card", "Two quick questions:\n\n```clarify\n{}\n```");
    const before = [user("u1", "Plan my week"), card];
    const view = await render(<Thread messages={before} {...idle} />);

    const answer = user("u2", "Busy days: Monday");
    await act(async () =>
      view.rerender(<Thread messages={[...before, answer]} streaming={false} sendingMessageId="u2" />),
    );

    expect(mockSeen.get("card")).toEqual({ prior: "Plan my week", next: "Busy days: Monday" });
  });
});

describe("streaming leaves every other row alone", () => {
  it("a reply's text growing re-renders no row through the neighbours", async () => {
    const history = [user("u1", "Hi"), reply("r1"), user("u2", "Why?")];
    const streaming = { ...reply("streaming", ""), renderKey: "streaming" } as Message;
    const view = await render(<Thread messages={[...history, streaming]} streaming sendingMessageId={null} />);
    mockRowRenders.clear();

    // The screen re-renders with a new list whose user messages and order are the same.
    await act(async () =>
      view.rerender(<Thread messages={[...history, { ...streaming }]} streaming sendingMessageId={null} />),
    );

    expect([...mockRowRenders.keys()]).toEqual(["streaming"]);
  });
});
