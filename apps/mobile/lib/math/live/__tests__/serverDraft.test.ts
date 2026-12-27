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
    "2<3",
    "4\\ne 4",
    "4\\ne |x|",
    "x+x=\\quad",
    "(-4)^{0.5}",
    "(-4)^{1/2}",
  ])("asks about %s", (math) => {
    expect(draftToAsk(`$${math}$`)).toBe(math);
  });

  it.each(["2<", "4\\ne", "4\\neq ", "x+||", "||x", "|x|+|", "|x||", "\\frac{x}{}", "\\sin()", "x+", "(-4)^{}", "12", "7"])(
    "waits for the rest of %s",
    (math) => {
      expect(draftToAsk(`$${math}$`)).toBeNull();
    },
  );
});
