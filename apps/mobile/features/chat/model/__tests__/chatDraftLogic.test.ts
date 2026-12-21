import {
  resolveActiveChatId,
  shareEmptyChatCheck,
  chatHasThreadContent,
  shouldDiscardOnNewChat,
  shouldProbeEmptyChat,
  shouldProbePreviousChat,
  markChatHasAssistant,
  clearKnownAssistantChats,
  KNOWN_ASSISTANT_CHATS_KEPT,
} from "@/features/chat/model/draftLogic";

describe("chatDraftLogic", () => {
  it("shouldDiscardOnNewChat only when the route effect will not", () => {
    expect(shouldDiscardOnNewChat(undefined)).toBe(true);
    expect(shouldDiscardOnNewChat("chat-1")).toBe(false);
  });

  it("shareEmptyChatCheck coalesces overlapping runs for the same chat", async () => {
    let runs = 0;
    const run = () =>
      new Promise<void>((resolve) => {
        runs += 1;
        setTimeout(resolve, 20);
      });
    await Promise.all([
      shareEmptyChatCheck("c1", run),
      shareEmptyChatCheck("c1", run),
    ]);
    expect(runs).toBe(1);
    await shareEmptyChatCheck("c1", run);
    expect(runs).toBe(2);
  });

  it("resolveActiveChatId prefers committed chat over draft", () => {
    expect(resolveActiveChatId("chat-1", "draft-1")).toBe("chat-1");
    expect(resolveActiveChatId(null, "draft-1")).toBe("draft-1");
    expect(resolveActiveChatId(null, null)).toBeNull();
  });

  it("chatHasThreadContent is true for a user-only in-flight turn", () => {
    expect(chatHasThreadContent([])).toBe(false);
    expect(chatHasThreadContent([{ role: "user" }])).toBe(true);
    expect(chatHasThreadContent([{ role: "assistant" }])).toBe(true);
  });

  it("shouldProbeEmptyChat skips when the thread already has a reply", () => {
    expect(shouldProbeEmptyChat(true)).toBe(false);
    expect(shouldProbeEmptyChat(false)).toBe(true);
  });

  it("shouldProbePreviousChat skips after New chat clears the message list", () => {
    clearKnownAssistantChats();
    markChatHasAssistant("chat-1");
    expect(
      shouldProbePreviousChat({ chatId: "chat-1", messagesHadAssistant: false }),
    ).toBe(false);
    expect(
      shouldProbePreviousChat({ chatId: "chat-2", messagesHadAssistant: false }),
    ).toBe(true);
    clearKnownAssistantChats();
  });

  it("remembers the most recent chats with a reply, a chat marked again counting as new", () => {
    const known = (chatId: string) => !shouldProbePreviousChat({ chatId, messagesHadAssistant: false });
    markChatHasAssistant("first");
    markChatHasAssistant("kept");
    for (let i = 0; i < KNOWN_ASSISTANT_CHATS_KEPT - 2; i += 1) markChatHasAssistant(`chat-${i}`);
    markChatHasAssistant("kept");
    markChatHasAssistant("newest");
    expect(known("first")).toBe(false);
    expect(known("kept")).toBe(true);
    expect(known("newest")).toBe(true);
    expect(known("chat-0")).toBe(true);
    clearKnownAssistantChats();
  });
});
