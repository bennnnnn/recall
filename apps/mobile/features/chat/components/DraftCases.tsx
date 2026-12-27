import { useContext, useState, type ReactNode } from "react";
import { StyleSheet, View } from "react-native";
import Svg, { Path } from "react-native-svg";

import { MathDraftSize } from "@/features/chat/components/mathDraftSize";
import { Space } from "@/lib/theme/space";

/** Equations solved together: a brace as tall as the rows beside it. */
export function DraftCases({ color, children }: { color: string; children: ReactNode }) {
  return (
    <View style={styles.cases} testID="math-cases">
      <Brace color={color} />
      <View style={styles.rows}>{children}</View>
    </View>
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
