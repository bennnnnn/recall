import { renderHook } from "@testing-library/react-native";

import { useDrawerNavigation } from "@/features/chat/drawer/useDrawerNavigation";
import { useMessageFeedback } from "@/features/chat/hooks/useMessageFeedback";
import { runChatTurnCommands, type ChatTurnEffects } from "@/features/chat/model/chatTurnEffects";
import { beginTurnOutcome, reportTurnOutcome } from "@/features/chat/model/turnOutcome";
import { onAppEvent } from "@/lib/appEvents";

/** What the store rating listens to: a signal lost here would end its asks without a word. */
jest.mock("@/lib/api", () => ({ api: { setMessageFeedback: jest.fn(async () => undefined) } }));
jest.mock("@/lib/sentry", () => ({ reportFailure: jest.fn() }));
jest.mock("@/lib/reportRecoverableError", () => ({ reportRecoverableError: jest.fn() }));
jest.mock("@/contexts/actionFeedbackCore", () => ({ useActionFeedbackOptional: () => null }));
jest.mock("@/contexts/NavigationActions", () => ({ useNavigationActions: () => ({ run: (go: () => void) => go() }) }));
jest.mock("expo-router", () => ({ useRouter: () => ({ push: jest.fn() }) }));
jest.mock("@/features/attachments/model/galleryListCache", () => ({ prefetchGallery: jest.fn() }));
jest.mock("@/features/chat/drawer/drawer", () => ({ closeDrawer: jest.fn(), openPlansGlobal: jest.fn(), startNewChatGlobal: jest.fn() }));
jest.mock("@/features/chat/model/chatListCache", () => ({ noteChatListChanged: jest.fn() }));
jest.mock("@/features/chat/model/openedPage", () => ({ withdrawFromOpenedPage: jest.fn() }));
jest.mock("@/features/chat/model/latencyReporter", () => ({ reportChatTurnOutcome: jest.fn() }));
jest.mock("@/lib/api/consentRefusal", () => ({ notifyConsentRequired: jest.fn() }));

function heard<K extends Parameters<typeof onAppEvent>[0]>(name: K) {
  const listener = jest.fn();
  stops.push(onAppEvent(name, listener));
  return listener;
}
const stops: (() => void)[] = [];
afterEach(() => { stops.splice(0).forEach((stop) => stop()); });

it.each([["complete", [[{ whole: true }]]], ["error", [[{ whole: false }]]], ["interrupted", [[{ whole: false }]]], ["stopped", []]] as const)(
  "a reply that ends %s",
  (completion, calls) => {
    const ended = heard("replyEnded");
    beginTurnOutcome();
    reportTurnOutcome(completion);
    expect(ended.mock.calls).toEqual(calls);
  },
);

it("a regenerate asks for a reply", () => {
  const asked = heard("replyAsked");
  const popForRegenerate = jest.fn();
  runChatTurnCommands([{ type: "pop_for_regenerate" }], { popForRegenerate } as unknown as ChatTurnEffects);
  expect(popForRegenerate).toHaveBeenCalledTimes(1);
  expect(asked).toHaveBeenCalledTimes(1);
});

it("a thumb says which way, and taking it back says nothing", async () => {
  const rated = heard("replyRated");
  const id = "11111111-1111-4111-8111-111111111111";
  const { result } = await renderHook(() => useMessageFeedback({ token: "t", chatId: "c", editThread: jest.fn(), t: (key) => key }));
  result.current(id, "up");
  result.current(id, "down");
  result.current(id, null);
  expect(rated.mock.calls).toEqual([[{ up: true }], [{ up: false }]]);
});

it("the drawer's New chat", async () => {
  const tapped = heard("newChatTapped");
  const { result } = await renderHook(() => useDrawerNavigation("t"));
  result.current.newChat();
  expect(tapped).toHaveBeenCalledTimes(1);
});
