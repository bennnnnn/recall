import {
  resetComposerDraftsForAccount,
  resetComposerDraftResetListenersForTest,
  subscribeComposerDraftReset,
} from "@/features/chat/model/composerDraftReset";
import { isPadMathDraft, notePadMathDraft } from "@/features/chat/model/padMathDrafts";

describe("composerDraftReset", () => {
  afterEach(() => {
    resetComposerDraftResetListenersForTest();
  });

  it("notifies the mounted composer so sign-out can wipe drafts", () => {
    const listener = jest.fn();
    const unsubscribe = subscribeComposerDraftReset(listener);
    resetComposerDraftsForAccount();
    expect(listener).toHaveBeenCalledTimes(1);
    unsubscribe();
    resetComposerDraftsForAccount();
    expect(listener).toHaveBeenCalledTimes(1);
  });

  // A session the server ended keeps its drafts file, so its maths marks were left in memory
  // for the next account: its own draft of the same text was drawn as maths (review of #3197).
  it("forgets which drafts were maths, mounted chat or not", () => {
    notePadMathDraft("x^2 + 1");
    resetComposerDraftsForAccount();
    expect(isPadMathDraft("x^2 + 1")).toBe(false);
  });
});
