import React from "react";
import { Text } from "react-native";
import { act, render } from "@testing-library/react-native";
import { useChatHighlightScroll } from "@/features/chat/hooks/useChatHighlightScroll";
import type { Message } from "@/lib/api";
import { getSessionGeneration } from "@/lib/auth/session";
import { clearChatHighlightGlobal } from "@/features/chat/drawer/drawer";

jest.mock("@/lib/auth/session", () => ({ getSessionGeneration: jest.fn(() => 0) }));
const scroll = jest.fn();
const load = jest.fn(async (_id: string) => true);
const router = { setParams: jest.fn() };
const listRef = { current: { scrollToIndex: scroll } };
const message = (id: string): Message => ({ id, role: "user", content: id, model: null, created_at: "2026-01-01" });
const initial = [message("latest")];
let highlight: string | null;
function Probe({ routeId = "chat-a", chatId = routeId, target, messages = initial, chatLoading = false }: {
  routeId?: string; chatId?: string; target?: string; messages?: Message[]; chatLoading?: boolean;
}) {
  const result = useChatHighlightScroll({
    routeChatId: routeId, chatId, routeHighlightMessage: target, messages,
    chatLoading, token: "token", openAround: load,
    router: router as never, listRef: listRef as never,
  });
  React.useLayoutEffect(() => { highlight = result.highlightedMessageId; });
  return <Text>{result.highlightedMessageId ?? "none"}</Text>;
}
const frames = new Map<number, (time: number) => void>();
let nextFrame = 0;
async function flushFrames() {
  await act(async () => {
    const callbacks = [...frames.values()]; frames.clear(); callbacks.forEach((fn) => fn(0));
  });
}
beforeEach(() => {
  jest.useFakeTimers(); jest.clearAllMocks(); frames.clear(); (getSessionGeneration as jest.Mock).mockReturnValue(0);
  jest.spyOn(globalThis, "requestAnimationFrame").mockImplementation((fn) => { frames.set(++nextFrame, fn); return nextFrame; });
  jest.spyOn(globalThis, "cancelAnimationFrame").mockImplementation((id) => { if (id != null) frames.delete(id); });
});
afterEach(() => { jest.restoreAllMocks(); jest.useRealTimers(); });

it.each(["navigate", "logout", "unmount"])("drops a queued search-result scroll after %s", async (change) => {
  const view = await render(<Probe target="latest" />);
  if (change === "navigate") await view.rerender(<Probe routeId="chat-b" />);
  if (change === "logout") (getSessionGeneration as jest.Mock).mockReturnValue(1);
  if (change === "unmount") await view.unmount();
  await flushFrames();
  expect(scroll).not.toHaveBeenCalled();
});

it("does not page a different conversation for an old search hit", async () => {
  // Chat A's hit waits for A's history; chat B opens before it lands.
  const view = await render(<Probe target="old-a" chatLoading />);
  await view.rerender(<Probe routeId="chat-b" />);
  expect(load).not.toHaveBeenCalled();
  expect(highlight).toBeNull();
});

it("does not let an older highlight timeout clear the next search hit", async () => {
  const view = await render(<Probe target="latest" />);
  await flushFrames();
  await act(async () => { jest.advanceTimersByTime(2000); });
  await view.rerender(<Probe routeId="chat-b" target="match-b" messages={[message("match-b")]} />);
  await flushFrames();
  await act(async () => { jest.advanceTimersByTime(1500); });
  expect(highlight).toBe("match-b");
  await act(async () => { jest.advanceTimersByTime(2000); });
  expect(highlight).toBeNull();
});

it("does not read the window again when it could not be read", async () => {
  load.mockResolvedValueOnce(false);
  const view = await render(<Probe target="old-a" />);
  expect(load).toHaveBeenCalledTimes(1);
  await act(async () => {});
  await view.rerender(<Probe target="old-a" messages={[message("other"), ...initial]} />);
  expect(load).toHaveBeenCalledTimes(1);
  expect(highlight).toBeNull();
});

it("reaches a hit far back in the chat with one read of its window (NET-18)", async () => {
  let shown!: (value: boolean) => void;
  load.mockReturnValueOnce(new Promise((resolve) => { shown = resolve; }));
  const view = await render(<Probe target="hit-1000" />);
  expect(load).toHaveBeenCalledWith("hit-1000");
  // Re-renders while the window is on its way read nothing more.
  await view.rerender(<Probe target="hit-1000" messages={[message("noise"), ...initial]} />);
  const window = [message("before"), message("hit-1000"), message("after")];
  await act(async () => { shown(true); });
  await view.rerender(<Probe target="hit-1000" messages={window} />);
  await flushFrames();
  expect(load).toHaveBeenCalledTimes(1);
  expect(scroll).toHaveBeenCalledWith({ index: 1, animated: true, viewPosition: 0.5 });
});

// Library's "Open in chat" for a row another device added, in a chat this view loaded whole: nothing
// was left to page, so its window was never read and the request stayed set (review of #3163).
it("reads the window of a hit missing from a thread with nothing more to page", async () => {
  await render(<Probe target="from-laptop" />);
  expect(load).toHaveBeenCalledWith("from-laptop");
});

it("waits for the destination conversation before paging a search hit", async () => {
  const view = await render(<Probe routeId="chat-b" chatId="chat-a" target="old-b" />);
  expect(load).not.toHaveBeenCalled();
  await view.rerender(<Probe routeId="chat-b" target="old-b" />);
  expect(load).toHaveBeenCalledTimes(1);
});

it("scrolls to the hit's latest index once its window is shown", async () => {
  const view = await render(<Probe target="old-a" />);
  expect(load).toHaveBeenCalledTimes(1);
  await view.rerender(<Probe target="old-a" messages={[message("old-a"), ...initial]} />);
  await view.rerender(<Probe target="old-a" messages={[message("even-older"), message("old-a"), ...initial]} />);
  await flushFrames();
  expect(scroll).toHaveBeenCalledWith({ index: 1, animated: true, viewPosition: 0.5 });
});

it("waits for cached history revalidation before trying its first older page", async () => {
  const view = await render(<Probe target="older-hit" chatLoading />);
  expect(load).not.toHaveBeenCalled();
  await view.rerender(<Probe target="older-hit" />);
  expect(load).toHaveBeenCalledTimes(1);
});

it.each(["latest", "older-hit"])("cancels the prior same-chat %s target when a title result is selected", async (target) => {
  const view = await render(<Probe target={target} chatLoading />);
  await act(async () => { clearChatHighlightGlobal(); });
  await view.rerender(<Probe />);
  await flushFrames();
  expect(highlight).toBeNull();
  expect(load).not.toHaveBeenCalled();
  expect(scroll).not.toHaveBeenCalled();
});
