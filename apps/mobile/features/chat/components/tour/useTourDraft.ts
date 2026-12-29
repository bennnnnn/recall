import { useCallback, useState } from "react";

import { useMathKeyboardInsert } from "@/features/chat/hooks/useMathKeyboardInsert";
import { mathKeySpec } from "@/lib/math/keyboard/pages";

/** A draft of the tour's own, typed by the calculator's real keys and kept nowhere. */
export function useTourDraft() {
  const [input, setInput] = useState("");
  const math = useMathKeyboardInsert({ input, setInput });
  const { insertSymbol } = math;
  const pressKey = useCallback((id: string) => insertSymbol(mathKeySpec(id)), [insertSymbol]);
  return { input, setInput, math, pressKey };
}
