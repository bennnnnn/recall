import { spliceMathBackspace } from "@/lib/math/keyboard/draftSlots";
import { mathKeySpec } from "@/lib/math/keyboard/pages";
import {
  autoAdvanceNextEmptySlot, caretStepLeft, caretStepRight, spliceMathInsert, tapAdvancesToNextSlot,
} from "@/lib/math/keyboard/symbols";

/** What the pad types for these keys, `‸` where the caret ends. */
function press(keys: string): string {
  let text = "";
  let at = { start: 0, end: 0 };
  const put = (caret: number) => { at = { start: caret, end: caret }; };
  for (const key of keys.split(" ")) {
    if (key === "→") put(caretStepRight(text, at.start));
    else if (key === "←") put(caretStepLeft(text, at.start));
    else if (key === "⌫") ({ text, selection: at } = spliceMathBackspace(text, at));
    else {
      const spec = mathKeySpec(/^\d$/.test(key) ? `digit-${key}` : key);
      const jump = tapAdvancesToNextSlot(text, at.start, spec.id);
      if (jump !== null) {
        put(jump);
        continue;
      }
      const typed = spliceMathInsert(text, at, spec);
      const next = autoAdvanceNextEmptySlot(text, at.start, typed.text, typed.selection.start, spec);
      ({ text, selection: at } = typed);
      if (next !== null) put(next);
    }
  }
  return `${text.slice(0, at.start)}‸${text.slice(at.start)}`;
}

it.each([
  // A sign starts a box, and only a whole value moves on from it.
  ["frac minus 3 frac 4", "$\\frac{-3}{4‸}$"],
  ["frac minus pi 4", "$\\frac{-\\pi }{4‸}$"],
  ["frac pi 4", "$\\frac{\\pi }{4‸}$"],
  ["frac 3 frac 4", "$\\frac{3}{4‸}$"],
  ["frac 5 fact frac 3", "$\\frac{5!}{3‸}$"],
  ["frac 5 percent frac 3", "$\\frac{5\\%}{3‸}$"],
  // With no value typed yet, in an empty box or after a sign, the key types.
  ["frac cbrt frac 7", "$\\frac{\\sqrt[3]{\\frac{7‸}{}}}{}$"],
  ["frac 3 plus frac 1", "$\\frac{3+\\frac{1‸}{}}{}$"],
  // A bar inside a box is that box's own.
  ["abs sqrt abs 5 7 ⌫", "$|\\sqrt{|5‸|}|$"],
  ["abs frac 9 → abs 7 ⌫", "$|\\frac{9}{|‸|}|$"],
  // A letter after a symbol's name stays out of it.
  ["var-x ← floor 2", "$\\lfloor 2‸\\rfloor x$"],
])("%s", (keys, draft) => expect(press(keys)).toBe(draft));
