import { useRef, useState } from "react";
import type { GestureResponderEvent, ViewInstance } from "react-native";

import { keepTouchFromDrawer } from "@/features/chat/drawer/heldTouch";
import { selection as hapticSelection } from "@/lib/haptics";
import type { MathKeyboardSymbol } from "@/lib/math/keyboard/catalog";
import { choiceAt, choicesFrame, type ChoicesFrame } from "@/lib/math/keyboard/choices";

type Held = { frame: ChoicesFrame; choices: readonly MathKeyboardSymbol[]; picked: number | null };

/** What a key needs to open its choices and follow the finger that holds it. */
export type HoldHandlers = {
  onHold: (choices: readonly MathKeyboardSymbol[], row: number, col: number) => void;
  onSlide: (event: GestureResponderEvent) => void;
  onRelease: () => void;
  onCancel: () => void;
};

/**
 * The key held down on the math pad: its choices open over it, the finger slides to one and lets
 * go. Let go anywhere else, they stay for a tap.
 */
export function useHeldKey(keyHeight: number, onInsert: (spec: MathKeyboardSymbol) => void) {
  const padRef = useRef<ViewInstance>(null);
  const pad = useRef({ x: 0, y: 0 });
  const padWidth = useRef(0);
  const [held, setHeld] = useState<Held | null>(null);

  const close = () => setHeld(null);
  const choose = (spec: MathKeyboardSymbol) => {
    hapticSelection();
    setHeld(null);
    onInsert(spec);
  };
  const handlers: HoldHandlers = {
    onHold: (choices, row, col) => {
      keepTouchFromDrawer(); // a left-edge key's slide is no edge swipe
      hapticSelection();
      padRef.current?.measureInWindow((x, y) => { pad.current = { x, y }; });
      const frame = choicesFrame({ row, col, count: choices.length, keyHeight, padWidth: padWidth.current });
      setHeld({ frame, choices, picked: null });
    },
    onSlide: ({ nativeEvent }) => {
      if (!held) return;
      const at = choiceAt(held.frame, held.choices.length, nativeEvent.pageX - pad.current.x, nativeEvent.pageY - pad.current.y);
      if (at === held.picked) return;
      if (at !== null) hapticSelection();
      setHeld({ ...held, picked: at });
    },
    onRelease: () => {
      const spec = held && held.picked !== null ? held.choices[held.picked] : undefined;
      if (spec) choose(spec);
    },
    // The system took the touch: nothing is typed, and the choices stay for a tap.
    onCancel: () => setHeld((now) => now && { ...now, picked: null }),
  };
  return { padRef, onPadWidth: (width: number) => { padWidth.current = width; }, held, handlers, choose, close };
}
