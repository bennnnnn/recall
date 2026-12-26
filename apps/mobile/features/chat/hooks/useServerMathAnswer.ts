import { useEffect, useState } from "react";

import { calculatorApi, type CalculatorAnswer } from "@/features/chat/calculatorApi";
import { useLatestRef } from "@/lib/latestRef";
import { draftToAsk } from "@/lib/math/live/serverDraft";

/** A pause in the typing this long asks: a key every quarter second asks once, at its end. */
const PAUSE_MS = 350;
const KEPT = 40;

type Landed = { draft: string; answer: CalculatorAnswer };

/**
 * The server's answer to a calculator draft the phone does not work out itself (letters,
 * equations, integrals, sums, limits), a moment after the last key; `null` until it lands,
 * with none to show, offline or signed out. Never another draft's.
 */
export function useServerMathAnswer(input: string, token: string | null, wanted: boolean): CalculatorAnswer | null {
  const draft = wanted && token ? draftToAsk(input) : null;
  // Newest last. Stepping back over a draft asks nothing again while the page is open.
  const [landed, setLanded] = useState<readonly Landed[]>([]);
  const tokenRef = useLatestRef(token);
  const known = landed.find((one) => one.draft === draft);
  const asks = draft !== null && !known;
  useEffect(() => {
    if (!draft || !asks) return;
    const call = new AbortController();
    const timer = setTimeout(() => {
      calculatorApi
        .calculate(tokenRef.current ?? "", draft, { signal: call.signal })
        .then((answer) => setLanded((before) => [...before.slice(-KEPT), { draft, answer }]))
        // Shows nothing, and asks again when the draft changes: Send still asks the chat.
        .catch((error: unknown) => {
          if (typeof __DEV__ !== "undefined" && __DEV__ && !call.signal.aborted) console.info("[calculator]", error);
        });
    }, PAUSE_MS);
    return () => {
      clearTimeout(timer);
      call.abort();
    };
  }, [asks, draft, tokenRef]);
  return known?.answer.kind ? known.answer : null;
}
