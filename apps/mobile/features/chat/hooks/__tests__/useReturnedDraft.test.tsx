import { act, renderHook } from "@testing-library/react-native";

import { type DraftReturnSlot, useReturnedDraft } from "@/features/chat/hooks/useReturnedDraft";
import type { ComposerSendDraft } from "@/features/chat/model/sendLogic";

const draft: ComposerSendDraft = { text: "hello", attachment: null };
const stash = jest.fn();
const composer = (restore: (d: ComposerSendDraft) => boolean) => ({ restoreComposerDraft: restore, stashComposerDraft: stash });
beforeEach(() => stash.mockClear());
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
    ({ settled }: { settled: boolean }) => useReturnedDraft({ slot: returned, chatId: "a", settled, typing: false, composer: composer(restore) }),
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

// Review of #2835: a draft held while newer text was typed was dropped when another chat
// opened, and the refused message was gone.
it("keeps it in its own chat's composer slot when another chat opens first", async () => {
  const restore = jest.fn(() => true);
  const returned = slot();
  const view = await renderHook(
    ({ chatId, settled }: { chatId: string; settled: boolean }) =>
      useReturnedDraft({ slot: returned, chatId, settled, typing: false, composer: composer(restore) }),
    { initialProps: { chatId: "a", settled: false } },
  );
  await act(async () => { returned.current(draft); });
  await act(async () => { view.rerender({ chatId: "b", settled: false }); });
  await act(async () => { view.rerender({ chatId: "b", settled: true }); });
  expect(restore).not.toHaveBeenCalled();
  expect(stash).toHaveBeenCalledWith("a", draft);
  expect(stash).toHaveBeenCalledTimes(1);
});

// Review of #2835: a draft the composer could not take (newer text typed while the send ran)
// was dropped, and the refused message was gone.
it("keeps a draft the composer cannot take yet, and returns it once the newer text is sent or cleared", async () => {
  let composerFree = false;
  const restore = jest.fn(() => composerFree);
  const returned = slot();
  const view = await renderHook(
    ({ typing }: { typing: boolean }) => useReturnedDraft({ slot: returned, chatId: "a", settled: true, typing, composer: composer(restore) }),
    { initialProps: { typing: true } },
  );
  await act(async () => { returned.current(draft); });
  expect(restore).toHaveBeenCalledTimes(1);
  composerFree = true;
  await act(async () => { view.rerender({ typing: false }); });
  expect(restore).toHaveBeenCalledTimes(2);
  expect(restore).toHaveBeenLastCalledWith(draft);
  await act(async () => { view.rerender({ typing: true }); });
  expect(restore).toHaveBeenCalledTimes(2);
});
