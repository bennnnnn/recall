import { renderHook } from "@testing-library/react-native";

import { useChatComposerWiring } from "@/features/chat/hooks/useChatComposerWiring";

type LiveTalkOptions = { ensureChatId: (isCurrent: () => boolean) => Promise<string | null> };
const mockLiveTalk = jest.fn((_options: unknown) => ({}));
jest.mock("@/features/speech/hooks/useLiveTalk", () => ({
  useLiveTalk: (options: unknown) => mockLiveTalk(options),
}));
jest.mock("@/features/chat/hooks/useComposerDictation", () => ({ useComposerDictation: () => ({}) }));

type Options = Parameters<typeof useChatComposerWiring>[0];

/** What live talk is given to learn its chat, before it starts a call. */
async function chatForCall(options: Partial<Options>, isCurrent = () => true) {
  const all = { token: "tok", chatId: "c", send: {}, scroll: {}, t: (key: string) => key, ...options } as unknown as Options;
  await renderHook(() => useChatComposerWiring(all));
  return (mockLiveTalk.mock.lastCall?.[0] as LiveTalkOptions).ensureChatId(isCurrent);
}

it("shows the newest page before a live talk call, so its turns never follow an old message (#3204)", async () => {
  let shown!: (value: boolean) => void;
  const scrollToLatest = () => new Promise<boolean>((resolve) => { shown = resolve; });
  let started: string | null | undefined;
  const call = chatForCall({ ensureChatId: async () => "c", scrollToLatest }).then((id) => { started = id; });
  await new Promise((resolve) => setTimeout(resolve, 0));
  expect(started).toBeUndefined();
  shown(true);
  await call;
  expect(started).toBe("c");
});

it("starts no call over an old page when the newest could not be read", async () => {
  expect(await chatForCall({ ensureChatId: async () => "c", scrollToLatest: async () => false })).toBeUndefined();
});

it("makes a new chat for the call only while the call is open", async () => {
  const discardEmptyChat = jest.fn();
  let open = true;
  // As `useEnsureChatId`: hung up while the chat was being made, it is not opened.
  const ensureChatId: Options["ensureChatId"] = async (view) => {
    open = false;
    if (view?.isCurrent()) return "new";
    view?.discard("new");
    return null;
  };
  expect(await chatForCall({ ensureChatId, discardEmptyChat }, () => open)).toBeNull();
  expect(discardEmptyChat).toHaveBeenCalledWith("new");
});

it("moves nothing when no chat could be made", async () => {
  const scrollToLatest = jest.fn(async () => true);
  expect(await chatForCall({ ensureChatId: async () => { throw new Error("offline"); }, scrollToLatest })).toBeNull();
  expect(scrollToLatest).not.toHaveBeenCalled();
});
