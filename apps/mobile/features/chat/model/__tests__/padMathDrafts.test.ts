import { forgetPadMathDrafts, isPadMathDraft, notePadMathDraft } from "@/features/chat/model/padMathDrafts";

afterEach(() => forgetPadMathDrafts());

describe("padMathDrafts", () => {
  it("keeps the 200 most recently written drafts, one written again counting as new", () => {
    notePadMathDraft("first");
    notePadMathDraft("kept");
    for (let i = 0; i < 198; i += 1) notePadMathDraft(`x = ${i}`);
    notePadMathDraft("kept");
    notePadMathDraft("newest");
    expect(isPadMathDraft("first")).toBe(false);
    expect(isPadMathDraft("kept")).toBe(true);
    expect(isPadMathDraft("newest")).toBe(true);
    expect(isPadMathDraft("x = 0")).toBe(true);
  });

  it("forgets every draft on sign-out", () => {
    notePadMathDraft("x + 1");
    forgetPadMathDrafts();
    expect(isPadMathDraft("x + 1")).toBe(false);
  });
});
