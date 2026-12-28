import { useContext, useState, type ReactNode } from "react";
import { StyleSheet, View } from "react-native";
import Svg, { Path } from "react-native-svg";

import { MathDraftSize } from "@/features/chat/components/mathDraftSize";
import { radicalStroke, type MathLayout } from "@/lib/math/layout";

/** A root's degree, as a share of the text beside it. */
export const RADICAL_INDEX_RATIO = 0.75;

function radicalLayout(em: number, contentWidth: number, contentHeight: number, hasIndex: boolean): MathLayout {
  const indexFont = Math.round(em * RADICAL_INDEX_RATIO);
  const lead = Math.max(em * 0.72, hasIndex ? em * 0.9 : em * 0.62);
  const barStart = lead;
  const barEnd = barStart + Math.max(contentWidth, em * 0.45) + em * 0.1;
  const height = Math.max(em * 1.35, contentHeight + em * 0.2);
  return {
    kind: "sqrt",
    width: barEnd,
    height,
    outer: 0,
    inkWidth: contentWidth,
    children: [],
    em,
    barStart,
    barEnd,
    index: hasIndex
      ? { left: 1, top: em * 0.02, width: em * 0.7, fontSize: indexFont, lineHeight: indexFont }
      : undefined,
  };
}

/** One stroke for the hook and the bar, matching the message radical. */
export function DraftRadical({
  color,
  index,
  indexEmpty = false,
  children,
}: {
  color: string;
  index?: ReactNode;
  /** The degree is still an empty box: the sign starts past it, never under it. */
  indexEmpty?: boolean;
  children: ReactNode;
}) {
  const [box, setBox] = useState({ width: 14, height: 18 });
  // A degree of one figure sits over the hook; past a longer one (`10`, `n²`) the sign starts further right.
  const [indexWidth, setIndexWidth] = useState(0);
  const { size: em } = useContext(MathDraftSize);
  const layout = radicalLayout(em, box.width, box.height, index != null);
  const shift = index != null ? Math.max(0, indexWidth - (indexEmpty ? 0 : em * 0.55)) : 0;
  const stroke = radicalStroke(layout);
  const bodyLeft = shift + (layout.barStart ?? 0);
  const bodyTop = em * 0.08;
  return (
    <View style={{ width: shift + layout.width, height: layout.height }} testID="math-sqrt">
      <Svg
        testID="math-radical-glyph"
        width={layout.width}
        height={layout.height}
        viewBox={`0 0 ${layout.width} ${layout.height}`}
        style={[StyleSheet.absoluteFill, { left: shift }]}
        pointerEvents="none"
      >
        <Path
          d={stroke.d}
          fill="none"
          stroke={color}
          strokeWidth={Math.max(1.1, em * 0.075)}
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      </Svg>
      {index && layout.index ? (
        <View
          testID="math-sqrt-degree"
          style={[styles.index, { left: layout.index.left, top: layout.index.top }]}
          onLayout={(event) => setIndexWidth(Math.ceil(event.nativeEvent.layout.width))}
        >
          {index}
        </View>
      ) : null}
      <View
        testID="math-sqrt-radicand"
        style={[styles.body, { left: bodyLeft, top: bodyTop }]}
        onLayout={(event) => {
          const width = Math.ceil(event.nativeEvent.layout.width);
          const height = Math.ceil(event.nativeEvent.layout.height);
          setBox((prev) => (prev.width === width && prev.height === height ? prev : { width, height }));
        }}
      >
        {children}
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  index: {
    position: "absolute",
  },
  body: {
    position: "absolute",
  },
});
