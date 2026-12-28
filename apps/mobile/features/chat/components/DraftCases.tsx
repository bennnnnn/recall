import { useContext, useState, type ReactNode } from "react";
import { StyleSheet, useWindowDimensions, View } from "react-native";
import Svg, { Path } from "react-native-svg";

import { MathDraftSize } from "@/features/chat/components/mathDraftSize";
import { spacedDraftMath } from "@/lib/math/keyboard/draftText";
import { parseSimpleLatex } from "@/lib/math/latexParse";
import { layoutMath } from "@/lib/math/layout";
import { Space } from "@/lib/theme/space";

/** The screen's width a row cannot use: the page's margins, the brace and the caret. */
const BESIDE = 72;
/** Points on the screen, whatever the phone's text size. */
const SMALLEST = 8;

/** Equations solved together, one to a row: a brace as tall as them beside it. A row does not wrap, so all are written smaller when one is wider than the screen. */
export function DraftCases({ color, rows, children }: { color: string; rows: string[]; children: ReactNode }) {
  const { size } = useContext(MathDraftSize);
  const screen = useWindowDimensions();
  const longest = Math.max(...rows.map((row) => layoutMath(parseSimpleLatex(spacedDraftMath(row)), size).width), 1);
  const room = (screen.width - BESIDE) / screen.fontScale;
  const fitting = Math.min(size, Math.max(SMALLEST / screen.fontScale, (size * room) / longest));
  return (
    <MathDraftSize.Provider value={{ base: fitting, size: fitting }}>
      <View style={styles.cases} testID="math-cases">
        <Brace color={color} />
        <View style={styles.rows}>{children}</View>
      </View>
    </MathDraftSize.Provider>
  );
}

function Brace({ color }: { color: string }) {
  const { size: em } = useContext(MathDraftSize);
  const [height, setHeight] = useState(em * 2);
  const width = em * 0.45;
  const [mid, bend] = [height / 2, Math.min(width, height / 4)];
  const spine = width / 2;
  return (
    <View
      style={{ width, alignSelf: "stretch", marginRight: em * 0.15 }}
      onLayout={(event) => setHeight(event.nativeEvent.layout.height)}
      testID="math-cases-brace"
    >
      <Svg width={width} height={height} viewBox={`0 0 ${width} ${height}`} pointerEvents="none" style={styles.brace}>
        <Path
          d={`M ${width} 1 Q ${spine} 1 ${spine} ${bend} V ${mid - bend} Q ${spine} ${mid} 1 ${mid} Q ${spine} ${mid} ${spine} ${mid + bend} V ${height - bend} Q ${spine} ${height - 1} ${width} ${height - 1}`}
          fill="none"
          stroke={color}
          strokeWidth={Math.max(1.1, em * 0.07)}
          strokeLinecap="round"
        />
      </Svg>
    </View>
  );
}

const styles = StyleSheet.create({
  cases: { flexDirection: "row", alignItems: "center" },
  rows: { alignItems: "flex-start", gap: Space.xs },
  brace: { position: "absolute" },
});
