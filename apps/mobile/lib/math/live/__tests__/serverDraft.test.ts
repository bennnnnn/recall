import { draftToAsk, isUnfinished } from "@/lib/math/live/serverDraft";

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

describe("isUnfinished", () => {
  it.each([
    "4+", "4 +", "4-", "4\\times ", "4\\div", "4^{}", "\\frac{4}{}", "\\frac{}{}", "\\sqrt{}", "\\sin()", "(4+3", "4+3)", "|x",
    "2<", "4\\neq ", "\\times 3", "4+\\times 3", "(4+)", "\\frac{4+}{2}", "=5", "4+=", "3.", "2^{-}", "2^{+}", "\\frac{2^{-}}{3}", "\\lim_{x\\to 0^{+}}2^{-}", "\\int_{}^{}x\\,dx", "4\\pm",
  ])("%s is not finished", (math) => {
    expect(isUnfinished(`$${math}$`)).toBe(true);
  });

  it.each([
    "4", "4+3", "3+4=", "-5", "+5", "4\\times -3", "4--3", "2<=3", "2>=3", "4\\ne 4", "|x||x|", "||x|-1|", "\\sqrt[3]{8}", "5!", "50%",
    "\\lim_{x\\to 0^{+}}\\frac{1}{x}", "[0,1)", "2 3", "x^{2}", "x^{-1}", "\\pm 3", "\\left(4+3\\right)", "30^{\\circ }", "\\sum_{n=1}^{3}n",
    "\\int_{-1}^{1}x\\,dx", "\\lim_{x\\to {0}^{-}}x", "\\lim_{x\\to {\\frac{\\pi }{2}}^{-}}\\tan(x)",
  ])("%s is whole", (math) => {
    expect(isUnfinished(`$${math}$`)).toBe(false);
  });

  it.each(["", "$$", "4+", "what is $4+$"])("says nothing of %p, which is no formula alone", (input) => {
    expect(isUnfinished(input)).toBe(false);
  });
});
