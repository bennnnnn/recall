import { renderHook } from "@testing-library/react-native";

import { useThreadEdits } from "@/features/chat/hooks/useThreadEdits";
import { initialChatTurnState } from "@/features/chat/model/chatTurnCore";

const mockStale = jest.fn();
jest.mock("@/features/chat/model/messageCache", () => ({
  markCachedChatPageStale: (chatId: string) => mockStale(chatId),
}));

function edits(onScreen: string) {
  const turn = { current: initialChatTurnState(onScreen, 1) };
  return renderHook(() => useThreadEdits({ chatId: onScreen, isCurrentView: () => true, step: jest.fn(), turn }));
}

beforeEach(() => mockStale.mockReset());

// A Live Talk turn saved after its call closed, for chat A while B is on screen: A's kept page,
// still fresh, opened with no read, and the held edit had nothing to land on (review of #3193).
it("makes the next open of a chat it holds an edit for read the server", async () => {
  const { result } = await edits("chat-b");
  expect(result.current((rows) => rows, "live_talk", "chat-a")).toBe(false);
  expect(mockStale).toHaveBeenCalledWith("chat-a");
});

it("leaves the kept page of the chat on screen alone", async () => {
  const { result } = await edits("chat-b");
  expect(result.current((rows) => rows, "live_talk", "chat-b")).toBe(true);
  expect(result.current((rows) => rows, "attachment_deleted")).toBe(true);
  expect(mockStale).not.toHaveBeenCalled();
});
