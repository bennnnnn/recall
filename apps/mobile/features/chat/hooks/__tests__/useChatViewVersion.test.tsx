import { act, renderHook } from "@testing-library/react-native";

import { useChatViewVersion } from "@/features/chat/hooks/useChatViewVersion";

jest.mock("@/lib/auth/session", () => ({ getSessionGeneration: () => 0 }));

it.each(["another chat opened", "New chat tapped"])("knows a view that has gone: %s", async (how) => {
  const { result, rerender } = await renderHook(({ id }: { id?: string }) => useChatViewVersion(id), { initialProps: {} });
  const stillOpen = result.current.now();
  expect(stillOpen()).toBe(true);
  if (how === "New chat tapped") await act(async () => { result.current.advance(); });
  else await rerender({ id: "chat-x" });
  expect(stillOpen()).toBe(false);
});
