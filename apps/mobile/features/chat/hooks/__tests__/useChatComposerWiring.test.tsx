import { renderHook } from "@testing-library/react-native";

import { useChatComposerWiring } from "@/features/chat/hooks/useChatComposerWiring";

type LiveTalkOptions = { ensureChatId: (isCurrent: () => boolean) => Promise<string | null>; viewNow: () => () => boolean };
const mockLiveTalk = jest.fn((_options: unknown) => ({}));
jest.mock("@/features/speech/hooks/useLiveTalk", () => ({
  useLiveTalk: (options: unknown) => mockLiveTalk(options),
}));
jest.mock("@/features/chat/hooks/useComposerDictation", () => ({ useComposerDictation: () => ({}) }));

const viewNow = () => () => true;
type Options = Parameters<typeof useChatComposerWiring>[0];

/** What live talk is given to learn its chat, before it starts a call. */
async function chatForCall(options: Partial<Options>, isCurrent = () => true) {
  const all = { token: "tok", chatId: "c", send: {}, scroll: {}, view: { now: viewNow }, t: (key: string) => key, ...options } as unknown as Options;
  await renderHook(() => useChatComposerWiring(all));
  return (mockLiveTalk.mock.lastCall?.[0] as LiveTalkOptions).ensureChatId(isCurrent);
}

it("shows the newest page before a live talk call, so its turns never follow an old message (#3204)", async () => {
  let shown!: (value: boolean) => void;
  const showNewest = () => new Promise<boolean>((resolve) => { shown = resolve; });
  let started: string | null | undefined;
  const call = chatForCall({ ensureChatId: async () => "c", showNewest }).then((id) => { started = id; });
  await new Promise((resolve) => setTimeout(resolve, 0));
  expect(started).toBeUndefined();
  shown(true);
  await call;
  expect(started).toBe("c");
});

it("starts no call over an old page when the newest could not be read", async () => {
  expect(await chatForCall({ ensureChatId: async () => "c", showNewest: async () => false })).toBeUndefined();
});

it("leaves a new chat to the composer when the call was hung up while it was made", async () => {
  const showNewest = jest.fn(async () => true);
  const isCurrent = () => false;
  const ensureChatId = jest.fn<ReturnType<Options["ensureChatId"]>, Parameters<Options["ensureChatId"]>>(async () => null);
  expect(await chatForCall({ ensureChatId, showNewest }, isCurrent)).toBeNull();
  expect(ensureChatId).toHaveBeenCalledWith({ isCurrent, keepsDraft: expect.any(Function) });
  expect(ensureChatId.mock.lastCall?.[0]?.keepsDraft?.()).toBe(true); // the same view
  expect(showNewest).not.toHaveBeenCalled();
});

it("moves nothing when no chat could be made", async () => {
  const showNewest = jest.fn(async () => true);
  expect(await chatForCall({ ensureChatId: async () => { throw new Error("offline"); }, showNewest })).toBeNull();
  expect(showNewest).not.toHaveBeenCalled();
});

it("lets a call know whether its chat is still the one open", async () => {
  await chatForCall({ ensureChatId: async () => "c", showNewest: async () => true });
  expect((mockLiveTalk.mock.lastCall?.[0] as LiveTalkOptions).viewNow).toBe(viewNow);
});
