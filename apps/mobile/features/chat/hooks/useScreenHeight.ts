import { useSafeAreaFrame } from "react-native-safe-area-context";

/**
 * The height the screens have: their own frame's (`ScreenFrame` gives the screens a
 * safe-area provider of their own, whose frame this is), not the window's.
 */
export function useScreenHeight(): number {
  return useSafeAreaFrame().height;
}
