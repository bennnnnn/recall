import { useEffect, useState } from "react";

/** Between two pieces: a reply's own pace on the phone, light enough to lay out each one. */
const TICK_MS = 60;

/** `text` arriving as a reply does, over about `ms`; whole at once when `instant`. */
export function useStreamedText(
  text: string,
  { started, playing, instant, ms }: { started: boolean; playing: boolean; instant: boolean; ms: number },
): { shown: string; done: boolean } {
  const [chars, setChars] = useState(0);
  const done = started && (instant || chars >= text.length);
  useEffect(() => {
    if (!started || !playing || done) return;
    const piece = Math.max(1, Math.ceil((text.length * TICK_MS) / ms));
    const timer = setInterval(() => setChars((shown) => shown + piece), TICK_MS);
    return () => clearInterval(timer);
  }, [done, ms, playing, started, text.length]);
  return { shown: started ? (done ? text : text.slice(0, chars)) : "", done };
}
