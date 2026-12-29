import { useRef, useState } from "react";
import type { GestureResponderEvent, ViewInstance } from "react-native";

import { keepTouchFromDrawer } from "@/features/chat/drawer/heldTouch";
import { selection as hapticSelection } from "@/lib/haptics";
import type { MathKeyboardSymbol } from "@/lib/math/keyboard/catalog";
import { choiceAt, choicesFrame, type ChoicesFrame } from "@/lib/math/keyboard/choices";
import { useAndroidBack } from "@/ui/overlay/useAndroidBack";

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
  const [held, showHeld] = useState<Held | null>(null);
  // What the touch handlers read: a flick and its lift can both come before the next render.
  const heldNow = useRef<Held | null>(null);
  const setHeld = (next: Held | null) => {
    heldNow.current = next;
    showHeld(next);
  };

  const close = () => setHeld(null);
  useAndroidBack(held !== null, close); // the choices first, then the pad
  const choose = (spec: MathKeyboardSymbol) => {
    hapticSelection();
    setHeld(null);
    onInsert(spec);
  };
  const handlers: HoldHandlers = {
    onHold: (choices, row, col) => {
      keepTouchFromDrawer(); // a left-edge key's slide is no edge swipe
      hapticSelection();
      // The touch's own coordinates: in Android's window ones the pad sits a status bar higher.
      padRef.current?.measure((_x, _y, _width, _height, x, y) => { pad.current = { x, y }; });
      const frame = choicesFrame({ row, col, count: choices.length, keyHeight, padWidth: padWidth.current });
      setHeld({ frame, choices, picked: null });
    },
    onSlide: ({ nativeEvent }) => {
      const now = heldNow.current;
      if (!now) return;
      const at = choiceAt(now.frame, now.choices.length, nativeEvent.pageX - pad.current.x, nativeEvent.pageY - pad.current.y);
      if (at === now.picked) return;
      if (at !== null) hapticSelection();
      setHeld({ ...now, picked: at });
    },
    onRelease: () => {
      const now = heldNow.current;
      const spec = now && now.picked !== null ? now.choices[now.picked] : undefined;
      if (spec) choose(spec);
    },
    // The system took the touch: nothing is typed, and the choices stay for a tap.
    onCancel: () => { if (heldNow.current) setHeld({ ...heldNow.current, picked: null }); },
  };
  return { padRef, onPadWidth: (width: number) => { padWidth.current = width; }, held, handlers, choose, close };
}
