/**
 * A turn's events (the message sent, the reply starting, the turn ending, a highlight) re-render
 * only the rows whose own flag changed: each row gets booleans worked out for it, never the
 * shared message ids, so every other row's memo holds.
 */
import { memo, type ReactElement, type ReactNode } from "react";
import { act, render } from "@testing-library/react-native";

import { useChatMessageList } from "@/features/chat/hooks/useChatMessageList";
import type { Message } from "@/lib/api";
import { messageListKey } from "@/lib/messageListLayout";

const mockRowRenders = new Map<string, number>();

// Each row's own body renders its error boundary once per render: counted by the row's key.
jest.mock("@/features/chat/components/MessageRowErrorBoundary", () => ({
  MessageRowErrorBoundary: ({ resetKey, children }: { resetKey: string; children: ReactNode }) => {
    mockRowRenders.set(resetKey, (mockRowRenders.get(resetKey) ?? 0) + 1);
    return children;
  },
}));
jest.mock("@/features/chat/components/MessageBubble", () => ({ MessageBubble: () => null }));
jest.mock("@/features/suggestions/components/RelatedPromptLines", () => ({ RelatedPromptLines: () => null }));
jest.mock("@/contexts/AuthContext", () => ({ useAuthOptional: () => null }));

const message = (id: string, role: "user" | "assistant"): Message =>
  ({ id, role, content: id, model: null, created_at: "2026-10-01T10:00:00Z" }) as Message;

type RenderItem = (info: { item: Message; index: number }) => ReactElement | null;

// As FlashList does: a cell renders again when its item or renderItem changes.
const Cell = memo(function Cell({ item, index, renderItem }: { item: Message; index: number; renderItem: RenderItem }) {
  return renderItem({ item, index });
});

type Turn = {
  messages: Message[];
  streaming: boolean;
  sendingMessageId: string | null;
  highlightedMessageId: string | null;
};
const noop = () => {};
const noRating = () => false;

function Thread(turn: Turn) {
  const { renderItem } = useChatMessageList({
    ...turn,
    finalizing: false,
    selectedModel: "free-chat",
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

const HISTORY = Array.from({ length: 6 }, (_, i) => [message(`u${i}`, "user"), message(`a${i}`, "assistant")]).flat();

let turn: Turn = { messages: HISTORY, streaming: false, sendingMessageId: null, highlightedMessageId: null };
let view: Awaited<ReturnType<typeof render>>;

async function rowsRenderedBy(change: Partial<Turn>): Promise<string[]> {
  mockRowRenders.clear();
  turn = { ...turn, ...change };
  await act(async () => view.rerender(<Thread {...turn} />));
  return [...mockRowRenders.keys()].sort();
}

describe("a turn's events re-render only the rows they change", () => {
  it("sending, the reply starting, done, a highlight and a sending mark", async () => {
    view = await render(<Thread {...turn} />);
    const sent = message("u6", "user");

    // The sent message, and the reply before it, which now has a message after it.
    expect(await rowsRenderedBy({ messages: [...HISTORY, sent], sendingMessageId: "u6" })).toEqual(["a5", "u6"]);
    // Each row read its neighbours from this list already: the next event re-renders none for them.
    expect(await rowsRenderedBy({ sendingMessageId: null })).toEqual(["u6"]);
    expect(await rowsRenderedBy({ sendingMessageId: "u6" })).toEqual(["u6"]);

    // The server's start frame: the reply's row arrives, the last reply moves from a5 to it and
    // the sent message is no longer sending.
    const streaming = message("streaming", "assistant");
    expect(
      await rowsRenderedBy({ messages: [...HISTORY, sent, streaming], streaming: true, sendingMessageId: null }),
    ).toEqual(["a5", "streaming", "u6"]);

    // The saved reply takes the streaming row's place: that row alone draws it.
    const saved = { ...message("a6", "assistant"), renderKey: "streaming" } as Message;
    expect(await rowsRenderedBy({ messages: [...HISTORY, sent, saved], streaming: false })).toEqual([
      "streaming",
    ]);

    expect(await rowsRenderedBy({ highlightedMessageId: "a3" })).toEqual(["a3"]);
    expect(await rowsRenderedBy({ highlightedMessageId: null })).toEqual(["a3"]);

    // A message marked sending, and the mark cleared on its own (the reducer clears it in
    // several places): that row alone, each time.
    expect(await rowsRenderedBy({ sendingMessageId: "u6" })).toEqual(["u6"]);
    expect(await rowsRenderedBy({ sendingMessageId: null })).toEqual(["u6"]);
  });
});
