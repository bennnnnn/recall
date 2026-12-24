import type { ReactNode } from "react";
import { Circle, Defs, Mask, Path, Rect } from "react-native-svg";

type CustomGlyphProps = {
  color: string;
  /** Stroke width in the 24-unit drawing space. */
  strokeWidth: number;
  /** Unique per rendered icon, for knockout masks. */
  maskId: string;
};

export type CustomGlyph = (props: CustomGlyphProps) => ReactNode;

/** A solid shape with a see-through mark cut out of it (not a painted-on mark). */
function knockout(shape: ReactNode, mark: ReactNode, { color, maskId }: CustomGlyphProps) {
  return (
    <>
      <Defs>
        <Mask id={maskId} maskUnits="userSpaceOnUse" x="0" y="0" width="24" height="24">
          <Rect x="0" y="0" width="24" height="24" fill="black" />
          {shape}
          {mark}
        </Mask>
      </Defs>
      <Rect
        x="0"
        y="0"
        width="24"
        height="24"
        fill={color}
        stroke="none"
        mask={`url(#${maskId})`}
      />
    </>
  );
}

/** The menu's three dots, solid: Lucide's outlined ones read as tiny rings (owner, 2026-12-24). */
function moreDots({ color }: CustomGlyphProps, vertical: boolean) {
  return (
    <>
      {[5, 12, 19].map((at) => (
        <Circle key={at} cx={vertical ? 12 : at} cy={vertical ? at : 12} r="1.75" fill={color} stroke="none" />
      ))}
    </>
  );
}

/**
 * Drawings Lucide does not have, in the same 24-unit grid and line weight.
 * `menu` is the two-line mark with the shorter bottom bar; the filled circles
 * and box are selected/done states, with the tick cut out of the fill; `stop`
 * and `pause` are solid media marks, `live-talk` the voice bars of a call, and
 * `scanner` the homework scanner's camera.
 */
export const CUSTOM_GLYPHS = {
  menu: ({ color, strokeWidth }) => (
    <>
      <Path d="M3.5 8.5h17" stroke={color} strokeWidth={strokeWidth} />
      <Path d="M3.5 15.5h10.5" stroke={color} strokeWidth={strokeWidth} />
    </>
  ),
  "check-circle-filled": (props) =>
    knockout(
      <Circle cx="12" cy="12" r="10" fill="white" stroke="none" />,
      <Path
        d="m8 12.25 2.75 2.75L16.25 9.25"
        fill="none"
        stroke="black"
        strokeWidth={props.strokeWidth}
        strokeLinecap="round"
        strokeLinejoin="round"
      />,
      props,
    ),
  "close-circle-filled": (props) =>
    knockout(
      <Circle cx="12" cy="12" r="10" fill="white" stroke="none" />,
      <Path
        d="M15 9l-6 6M9 9l6 6"
        fill="none"
        stroke="black"
        strokeWidth={props.strokeWidth}
        strokeLinecap="round"
      />,
      props,
    ),
  "checkbox-checked": (props) =>
    knockout(
      <Rect x="3" y="3" width="18" height="18" rx="5" fill="white" stroke="none" />,
      <Path
        d="m8 12.25 2.75 2.75L16.25 9.25"
        fill="none"
        stroke="black"
        strokeWidth={props.strokeWidth}
        strokeLinecap="round"
        strokeLinejoin="round"
      />,
      props,
    ),
  // The scanner: a camera whose body is a scan frame, round a solid lens (owner, 2026-12-24).
  // Lucide's scan-line read as a barcode reader.
  scanner: ({ color }) => (
    <>
      <Path d="M3 10V8.5A2.5 2.5 0 0 1 5.5 6h1.7a1 1 0 0 0 .8-.45L9 4h6l1 1.55a1 1 0 0 0 .8.45h1.7A2.5 2.5 0 0 1 21 8.5V10" />
      <Path d="M3 15v2.5A2.5 2.5 0 0 0 5.5 20H8M21 15v2.5a2.5 2.5 0 0 1-2.5 2.5H16" />
      <Circle cx="12" cy="13" r="3" fill={color} stroke="none" />
    </>
  ),
  "more-horizontal": (props) => moreDots(props, false),
  "more-vertical": (props) => moreDots(props, true),
  // Live talk: four rounded bars of a voice (ChatGPT's voice-mode mark), solid.
  "live-talk": ({ color }) => (
    <>
      {[8, 16, 12, 6].map((h, i) => (
        <Rect key={i} x={5.05 + i * 3.9} y={(24 - h) / 2} width="2.2" height={h} rx="1.1" fill={color} stroke="none" />
      ))}
    </>
  ),
  stop: ({ color }) => <Rect x="6" y="6" width="12" height="12" rx="2.5" fill={color} stroke="none" />,
  // Two solid bars, the stop square's partner: Lucide's outlined bars read as four lines.
  pause: ({ color }) => (
    <>
      <Rect x="6" y="5" width="4" height="14" rx="1.5" fill={color} stroke="none" />
      <Rect x="14" y="5" width="4" height="14" rx="1.5" fill={color} stroke="none" />
    </>
  ),
} satisfies Record<string, CustomGlyph>;

export type CustomIconName = keyof typeof CUSTOM_GLYPHS;
