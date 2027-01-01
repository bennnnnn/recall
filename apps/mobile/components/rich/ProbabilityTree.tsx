import { StyleSheet, Text, View } from "react-native";

import { formulaText } from "@/lib/math/formulaText";
import type { TeachingSpec } from "@/lib/math/teachingBlock";
import { useTheme } from "@/lib/theme/colors";
import { Radius } from "@/lib/theme/radius";
import { Space } from "@/lib/theme/space";
import { Type, Weight } from "@/lib/theme/type";

type Branch = {
  label: string;
  probability: string;
  conditional?: string | null;
  selected?: boolean;
  children?: Branch[];
};

function validBranch(value: unknown, leaf = false): value is Branch {
  if (!value || typeof value !== "object") return false;
  const node = value as Partial<Branch>;
  return (
    typeof node.label === "string" && !!node.label.trim() &&
    typeof node.probability === "string" && !!node.probability.trim() &&
    (node.conditional == null || typeof node.conditional === "string") &&
    (node.children === undefined || (
      Array.isArray(node.children) && node.children.length <= (leaf ? 0 : 6) &&
      node.children.every((child) => validBranch(child, true))
    ))
  );
}

/** Each row owns its portion of the trunk. The elbows still meet the
 * middle of each row when a longer label wraps or Dynamic Type grows. */
function Fork({ index, count }: { index: number; count: number }) {
  const theme = useTheme();
  const stroke = { backgroundColor: theme.textSecondary };
  return (
    <View style={s.fork}>
      {index > 0 && <View style={[s.vertical, s.above, stroke]} />}
      {index + 1 < count && <View style={[s.vertical, s.below, stroke]} />}
      <View style={[s.edge, stroke]} />
    </View>
  );
}

function Outcome({ node, parent }: { node: Branch; parent?: Branch }) {
  const theme = useTheme();
  const joint = formulaText(node.probability);
  const edge = node.conditional ? formulaText(node.conditional) : null;
  const calculation = parent && edge ? [formulaText(parent.probability), "×", edge, "=", joint].join(" ") : joint;
  return (
    <View
      accessible
      accessibilityLabel={[node.label, calculation].join(", ")}
      style={[s.outcome, node.selected === true && { backgroundColor: theme.surfaceAlt }]}
    >
      <Text style={[s.label, { color: theme.text }]}>{node.label}</Text>
      <Text style={[s.calculation, { color: theme.accent }]}>{calculation}</Text>
    </View>
  );
}

export function ProbabilityTree({ spec }: { spec: TeachingSpec }) {
  const theme = useTheme();
  const roots = spec.branches;
  if (!Array.isArray(roots) || roots.length < 2 || roots.length > 6 ||
      !roots.every((node): node is Branch => validBranch(node))) {
    return <Text style={[Type.body, { color: theme.text }]}>{spec.speech}</Text>;
  }
  return (
    <View testID="probability-tree">
      {roots.map((node, i) => (
        <View style={s.row} key={i}>
          <Fork index={i} count={roots.length} />
          {node.children?.length ? (
            <>
              <View style={s.first}>
                <Outcome node={node} />
                <View style={[s.link, { backgroundColor: theme.textSecondary }]} testID="tree-link" />
              </View>
              <View style={s.children}>
                {node.children.map((child, j, children) => (
                  <View style={s.row} key={j}>
                    <Fork index={j} count={children.length} />
                    <Outcome node={child} parent={node} />
                  </View>
                ))}
              </View>
            </>
          ) : <Outcome node={node} />}
        </View>
      ))}
    </View>
  );
}

const s = StyleSheet.create({
  row: { flexDirection: "row", alignItems: "center" },
  fork: { alignSelf: "stretch", justifyContent: "center" },
  above: { top: 0 },
  below: { bottom: 0 },
  vertical: { position: "absolute", left: 0, height: "50%", width: 1 },
  edge: { width: Space.sm, height: 1 },
  // No wider than its words, so the line to it meets them; the line on to its branches
  // takes up the rest of the first column, and the branches stay lined up.
  outcome: { flexShrink: 1, padding: Space.xs, borderRadius: Radius.row },
  first: { flex: 1, flexDirection: "row", alignItems: "center" },
  link: { flexGrow: 1, minWidth: Space.sm, height: 1 },
  children: { flex: 2 },
  label: { ...Type.body, ...Weight.semibold },
  calculation: { ...Type.caption, ...Weight.semibold, fontVariant: ["tabular-nums"] },
});
