import { useContext, useState, type ReactNode } from "react";
import { StyleSheet, useWindowDimensions, View } from "react-native";
import Svg, { Path } from "react-native-svg";

import { InSentBubble, MathDraftSize } from "@/features/chat/components/mathDraftSize";
import { userBubbleRoom } from "@/features/chat/components/userColumn";
import { draftRowWidth } from "@/lib/math/keyboard/draftRowWidth";
import { Space } from "@/lib/theme/space";

/** The page's width a draft cannot use: the composer's margins (64), the tap edges beside the drawing and the caret. */
const PAGE_EDGES = 82;
/** The padding of the drawing and of a row's box. */
const PADDING = 6;
/** The brace's width and the gap after it, of the text's size. */
const [BRACE_WIDTH, BRACE_GAP] = [0.45, 0.15];
const BRACE = BRACE_WIDTH + BRACE_GAP;
/** Points on the screen, whatever the phone's text size. */
const SMALLEST = 8;

/** Equations solved together, one to a row: a brace as tall as them beside it. A row does not wrap, so all are written smaller when one is wider than its room. */
export function DraftCases({ color, rows, children }: { color: string; rows: string[]; children: ReactNode }) {
  const { size } = useContext(MathDraftSize);
  const sent = useContext(InSentBubble);
  const screen = useWindowDimensions();
  const room = (sent ? userBubbleRoom(screen.width) : screen.width - PAGE_EDGES) - PADDING - BRACE * size;
  const smallest = SMALLEST / screen.fontScale;
  let fitting = size;
  // A fraction's bar and the boxes' padding do not shrink with the text, so the size is neared in steps.
  for (let width = Infinity; fitting > smallest; ) {
    width = Math.max(...rows.map((row) => draftRowWidth(row, fitting, screen.fontScale)));
    if (width <= room) break;
    fitting = Math.max(smallest, Math.min(fitting - 0.25, (fitting * room) / width));
  }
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
  const width = em * BRACE_WIDTH;
  const [mid, bend] = [height / 2, Math.min(width, height / 4)];
  const spine = width / 2;
  return (
    <View
      style={{ width, alignSelf: "stretch", marginRight: em * BRACE_GAP }}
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
