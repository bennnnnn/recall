import { useEffect, useMemo, useState } from "react";

/** Between two pieces: a reply's own pace on the phone, light enough to lay out each one. */
const TICK_MS = 60;

/** Where a piece ending at `at` stops: past the `$…$` it would cut, whose source would show. */
function pastFormula(letters: string[], at: number): number {
  let open = false;
  for (let i = 0; i < letters.length; i += 1) {
    if (i >= at && !open) return i;
    if (letters[i] === "\\") i += 1;
    else if (letters[i] === "$") open = !open;
  }
  return letters.length;
}

/** `text` arriving as a reply does, over about `ms`; whole at once when `instant`. */
export function useStreamedText(
  text: string,
  { started, playing, instant, ms }: { started: boolean; playing: boolean; instant: boolean; ms: number },
): { shown: string; done: boolean } {
  const [chars, setChars] = useState(0);
  // Whole characters: an emoji is two units, and half of one shows as a box.
  const letters = useMemo(() => Array.from(text), [text]);
  const done = started && (instant || chars >= letters.length);
  useEffect(() => {
    if (!started || !playing || done) return;
    const piece = Math.max(1, Math.ceil((letters.length * TICK_MS) / ms));
    const timer = setInterval(() => setChars((shown) => shown + piece), TICK_MS);
    return () => clearInterval(timer);
  }, [done, ms, playing, started, letters.length]);
  return { shown: started ? (done ? text : letters.slice(0, pastFormula(letters, chars)).join("")) : "", done };
}
