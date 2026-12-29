import type { EdgeInsets } from "react-native-safe-area-context";

/** The phone-size page a scene of the first tour is drawn on: the chat's parts and the scanner's (`features/tour`). */
export type Stage = { width: number; height: number; insets: EdgeInsets };

/** A place on it. */
export type Point = { x: number; y: number };
