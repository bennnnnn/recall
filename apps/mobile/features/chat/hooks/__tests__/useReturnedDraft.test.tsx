import { act, renderHook } from "@testing-library/react-native";

import { useReturnedDraft } from "@/features/chat/hooks/useReturnedDraft";

const draft = { text: "hello", attachment: null };

it("returns a refused send's text to the composer once the turn has settled", async () => {
  const restore = jest.fn(() => true);
  const view = await renderHook(
    ({ settled }: { settled: boolean }) => useReturnedDraft({ chatId: "a", settled, restore }),
    { initialProps: { settled: false } },
  );
  await act(async () => { view.result.current(draft); });
  expect(restore).not.toHaveBeenCalled();
  await act(async () => { view.rerender({ settled: true }); });
  expect(restore).toHaveBeenCalledWith(draft);
  // Once only.
  await act(async () => { view.rerender({ settled: true }); });
  expect(restore).toHaveBeenCalledTimes(1);
});

it("drops it when another chat opens first: it was that chat's", async () => {
  const restore = jest.fn(() => true);
  const view = await renderHook(
    ({ chatId, settled }: { chatId: string; settled: boolean }) => useReturnedDraft({ chatId, settled, restore }),
    { initialProps: { chatId: "a", settled: false } },
  );
  await act(async () => { view.result.current(draft); });
  await act(async () => { view.rerender({ chatId: "b", settled: false }); });
  await act(async () => { view.rerender({ chatId: "b", settled: true }); });
  expect(restore).not.toHaveBeenCalled();
});
