import { draftToAsk } from "@/lib/math/live/serverDraft";

describe("draftToAsk", () => {
  it.each([
    "|x||x|",
    "|x|\\,|x|",
    "\\left|x\\right|\\left|x\\right|",
    "||x|-1|",
    "|2\\cdot|x||",
    "3|x|+|y|",
    "2x<=6",
    "x+x=\\quad",
  ])("asks about %s", (math) => {
    expect(draftToAsk(`$${math}$`)).toBe(math);
  });

  it.each(["x+||", "||x", "|x|+|", "|x||", "\\frac{x}{}", "\\sin()", "x+", "12", "7"])(
    "waits for the rest of %s",
    (math) => {
      expect(draftToAsk(`$${math}$`)).toBeNull();
    },
  );
});
