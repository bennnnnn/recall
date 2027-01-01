import { ReactNode } from "react";
import { Text, View, useWindowDimensions, type StyleProp, type TextStyle } from "react-native";

import { InlineFlow } from "@/components/markdown/rules/inlineFlow";
import { formulaMayScroll } from "@/components/rich/mathColumn";
import { latexHasNestedMathView } from "@/lib/math/text";
import { italicEdge } from "@/components/rich/mathText/runs";
import { latexLeanEm } from "@/lib/math/glyphs";
import { MathText } from "@/components/rich/MathText";
import { splitStreamCaret, StreamingCursor } from "@/components/markdown/StreamingCursor";
import { mathSizeOf, withGreenTicks } from "@/components/markdown/rules/textWithMath";
import { splitInlineMath } from "@/lib/markdown/preprocess";
import { workoutPart } from "@/lib/markdown/workoutSection";
import { typedScriptsAsMath } from "@/lib/math/typedScripts";
import type { Theme } from "@/lib/theme/colors";

/** Prose and ``$...$`` math in one wrapping run, every piece in one colour. */
export function workoutInline(
  text: string,
  keyPrefix: string,
  textStyle: StyleProp<TextStyle>,
  color: string,
  tickColor?: string,
  insideFlow = false,
): ReactNode {
  const size = mathSizeOf(textStyle);
  // A power or a limit written in the words ("as x → 5^+") is drawn as one.
  const parts = splitInlineMath(typedScriptsAsMath(text));
  const children = parts.map((part, i) =>
    part.type === "math" ? (
      <MathText
        scrollOverflow
        key={`${keyPrefix}-m-${i}`}
        latex={part.value}
        textColor={color}
        fontSize={size}
      />
    ) : (
      <Text key={`${keyPrefix}-t-${i}`} style={textStyle} selectable>
        {tickColor
          ? withGreenTicks(part.value, tickColor, `${keyPrefix}-${i}`)
          : part.value}
      </Text>
    ),
  );
  // An existing InlineFlow needs the original pieces to keep punctuation
  // attached and build a single VoiceOver label for the whole sentence.
  if (insideFlow || parts.length < 2) return children;

  // Sibling Text boxes can wrap independently into columns. Give the whole
  // sentence one line breaker. View-based formulas need the word flow instead.
  const needsFlow = parts.some(
    (part) => part.type === "math" &&
      (latexHasNestedMathView(part.value) || formulaMayScroll(part.value, size)),
  );
  const last = parts.at(-1);
  return needsFlow ? (
    <InlineFlow style={{ flexDirection: "row", flexWrap: "wrap", alignItems: "baseline", flexShrink: 1 }}>
      {children}
    </InlineFlow>
  ) : (
    <WorkedSentence style={textStyle} ending={last?.type === "math" ? last.value : ""}>
      {children}
    </WorkedSentence>
  );
}

/** A nested formula has no box. Its last letter can lean into the next
 * word's space, or into the sentence's own padding at the end of a line. */
function WorkedSentence({ style, ending, children }: {
  style: StyleProp<TextStyle>;
  ending: string;
  children: ReactNode;
}) {
  const { fontScale } = useWindowDimensions();
  const edge = italicEdge(latexLeanEm(ending), mathSizeOf(style), fontScale, true);
  return <Text style={[style, { flexShrink: 1 }, edge]} selectable>{children}</Text>;
}

/**
 * A heading in bold at the margin, its maths drawn as maths ("Substitution $x = \tan t$",
 * "Solve for $t$"): a heading drawn as plain text showed the dollars and the LaTeX
 * (2026-11-11).
 */
export function workingHeading(
  text: string,
  key: string,
  label: StyleProp<TextStyle>,
  t: Theme,
  testID: string,
): ReactNode {
  const marked = splitStreamCaret(text);
  if (!marked.caret && !typedScriptsAsMath(marked.text).includes("$")) {
    return (
      <Text testID={testID} style={label}>
        {text}
      </Text>
    );
  }
  return (
    <View
      testID={testID}
      style={{ flexDirection: "row", flexWrap: "wrap", alignItems: "baseline" }}
    >
      {workoutInline(marked.text.trim(), key, label, t.assistantText)}
      {marked.caret ? <StreamingCursor /> : null}
    </View>
  );
}

/**
 * A part's letter, drawn whole before what the part asks: squeezed with the meaning in a
 * row that does not wrap, Android broke "(c)" as "(c" over ")" (2026-11-13).
 */
export function partLabelText(label: string, body: StyleProp<TextStyle>): React.ReactElement {
  return (
    <Text testID="workout-part-label" style={[body, { flexShrink: 0 }]}>
      {`${label} `}
    </Text>
  );
}

/** A line's part letter as written ("(c)", "Part (b):") and what follows it. */
export function partLabel(state: string): { label: string; rest: string } | null {
  const line = state.trim();
  const part = workoutPart(line);
  if (!part) return null;
  return { label: line.slice(0, line.length - part.title.length).trimEnd(), rest: part.title };
}
