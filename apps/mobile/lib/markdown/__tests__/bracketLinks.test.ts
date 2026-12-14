/**
 * `bracketLinks` gives what the patterns it replaced gave (review of #3065): each link shape
 * against its old pattern, on every string of up to five characters from the ones those
 * patterns read, and on the cases that once only an outside harness checked.
 */

import { bracketLinkFinder, replaceBracketLinks } from "@/lib/markdown/bracketLinks";

/** Each shape and the pattern it replaced. */
const SHAPES = [
  { name: "a link", shape: { urlOpen: "(", urlClose: ")" }, old: /\[([^\]]+)\]\(([^)]+)\)/g },
  { name: "an image", shape: { urlOpen: "(", urlClose: ")", image: true }, old: /!\[([^\]]*)\]\(([^)]+)\)/g },
  { name: "a model's $url$", shape: { urlOpen: "$", urlClose: "$", oneLine: true }, old: /\[([^\]\n]+)\]\$([^$\n]+?)\$/g },
  {
    name: "a name's nested target",
    shape: { urlOpen: "(", urlClose: ")", oneLine: true, nested: true },
    old: /\[([^\]\n]+)\]\(((?:[^()\n]|\([^()\n]*\))*)\)/g,
  },
] as const;

const marked = (whole: string, label: string, url: string) => `<${whole}|${label}|${url}>`;

/** Every string of up to `length` characters from `alphabet`. */
function allStrings(alphabet: readonly string[], length: number): string[] {
  let level = [""];
  const all = [""];
  for (let size = 1; size <= length; size += 1) {
    level = level.flatMap((text) => alphabet.map((ch) => text + ch));
    all.push(...level);
  }
  return all;
}

describe("bracketLinks", () => {
  const inputs = allStrings(["[", "]", "(", ")", "!", "$", "\n", "a"], 5);

  it.each(SHAPES)("replaces $name as its old pattern did, on every short string", ({ shape, old }) => {
    const differ = inputs.filter((text) => replaceBracketLinks(text, shape, marked) !== text.replace(old, marked));
    expect(differ).toEqual([]);
  });

  it.each([
    ["an empty label", "[](u) [a](u)", "[](u) <[a](u)|a|u>"],
    ["a run of `[` inside a label", "[[[a](u)", "<[[[a](u)|[[a|u>"],
    ["an empty address", "[a]() [b](u)", "[a]() <[b](u)|b|u>"],
    ["a label across a line", "[a\nb](u)", "<[a\nb](u)|a\nb|u>"],
  ])("a link: %s", (_what, text, replaced) => {
    expect(replaceBracketLinks(text, SHAPES[0].shape, marked)).toBe(replaced);
  });

  it("an image with no alt text, and a link that is no image", () => {
    expect(replaceBracketLinks("![](p.png) [a](u)", SHAPES[1].shape, marked)).toBe("<![](p.png)||p.png> [a](u)");
  });

  it("a nested target: its own brackets, an empty one, an unclosed group", () => {
    const shape = SHAPES[3].shape;
    expect(replaceBracketLinks("[Foo](w/Foo_(bar)) [x]()", shape, marked)).toBe(
      "<[Foo](w/Foo_(bar))|Foo|w/Foo_(bar)> <[x]()|x|>",
    );
    expect(replaceBracketLinks("[a](b(c) [d](e)", shape, marked)).toBe("[a](b(c) <[d](e)|d|e>");
  });

  // A caller (nameLines past a code span) may ask from a later point than the last link's end.
  it("finds the next link from any later point, as the pattern does from its lastIndex", () => {
    const text = "[a](1) x [b](2) [[c](3) [d]](4)";
    for (const shape of SHAPES) {
      const next = bracketLinkFinder(text, shape.shape);
      for (let from = 0; from <= text.length; from += 3) {
        const re = new RegExp(shape.old.source, "g");
        re.lastIndex = from;
        const match = re.exec(text);
        expect(next(from)).toEqual(
          match ? { index: match.index, end: match.index + match[0].length, label: match[1], url: match[2] } : null,
        );
      }
    }
  });
});
