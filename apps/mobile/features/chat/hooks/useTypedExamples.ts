import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";

import { useReduceMotion } from "@/lib/theme/motion";
import { useLowPower } from "@/lib/power/lowPower";

/** Things to ask, one per kind of help. Keep each under 200 pt wide in every language, the box's
 * room on a 360 pt phone: longer ones were cut off ("Snap a math proble…"). */
export const EXAMPLE_KEYS = [
  "chat.example_learn",
  "chat.example_solve",
  "chat.example_write",
  "chat.example_plan",
  "chat.example_why",
] as const;

const REST_MS = 1_600;
const TYPE_MS = 55;
const READ_MS = 1_800;
const ERASE_MS = 22;

/**
 * The empty box's examples, typed and erased one after another; null while it says its own
 * words: before the first, once off (`on`), and for a phone that reduces motion or saves power.
 */
export function useTypedExamples(on: boolean): string | null {
  const { t } = useTranslation();
  const still = useReduceMotion();
  const lowPower = useLowPower();
  const running = on && !still && !lowPower;
  const [text, setText] = useState<string | null>(null);

  useEffect(() => {
    if (!running) return;
    let example = 0;
    let shown = 0;
    let erasing = false;
    let timer: ReturnType<typeof setTimeout>;
    const step = () => {
      // By whole characters, never half of one.
      const letters = Array.from(t(EXAMPLE_KEYS[example]));
      shown += erasing ? -1 : 1;
      setText(letters.slice(0, shown).join(""));
      let wait = erasing ? ERASE_MS : TYPE_MS;
      if (!erasing && shown === letters.length) {
        erasing = true;
        wait = READ_MS;
      } else if (erasing && shown === 0) {
        erasing = false;
        example = (example + 1) % EXAMPLE_KEYS.length;
        wait = TYPE_MS * 6;
      }
      timer = setTimeout(step, wait);
    };
    timer = setTimeout(step, REST_MS);
    return () => {
      clearTimeout(timer);
      setText(null);
    };
  }, [running, t]);

  return running ? text : null;
}
