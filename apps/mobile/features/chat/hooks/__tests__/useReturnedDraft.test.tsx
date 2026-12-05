import { act, renderHook } from "@testing-library/react-native";

import { type DraftReturnSlot, useReturnedDraft } from "@/features/chat/hooks/useReturnedDraft";
import type { ComposerSendDraft } from "@/features/chat/model/sendLogic";

const draft: ComposerSendDraft = { text: "hello", attachment: null };
// The chat's turn hands a returned draft through this slot, as ChatScreen binds it.
function slot(): DraftReturnSlot & { current: (returned: ComposerSendDraft) => void } {
  const made = {
    current: (_returned: ComposerSendDraft) => {},
    forward: (returned: ComposerSendDraft) => made.current(returned),
    bind: (target: (returned: ComposerSendDraft) => void) => {
      made.current = target;
    },
  };
  return made;
}

it("returns a refused send's text to the composer once the turn has settled", async () => {
  const restore = jest.fn(() => true);
  const returned = slot();
  const view = await renderHook(
    ({ settled }: { settled: boolean }) => useReturnedDraft({ slot: returned, chatId: "a", settled, restore }),
    { initialProps: { settled: false } },
  );
  await act(async () => { returned.current(draft); });
  expect(restore).not.toHaveBeenCalled();
  await act(async () => { view.rerender({ settled: true }); });
  expect(restore).toHaveBeenCalledWith(draft);
  // Once only.
  await act(async () => { view.rerender({ settled: true }); });
  expect(restore).toHaveBeenCalledTimes(1);
});

it("drops it when another chat opens first: it was that chat's", async () => {
  const restore = jest.fn(() => true);
  const returned = slot();
  const view = await renderHook(
    ({ chatId, settled }: { chatId: string; settled: boolean }) =>
      useReturnedDraft({ slot: returned, chatId, settled, restore }),
    { initialProps: { chatId: "a", settled: false } },
  );
  await act(async () => { returned.current(draft); });
  await act(async () => { view.rerender({ chatId: "b", settled: false }); });
  await act(async () => { view.rerender({ chatId: "b", settled: true }); });
  expect(restore).not.toHaveBeenCalled();
});
