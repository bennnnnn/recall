import { useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Pressable, StyleSheet, Text, View } from "react-native";

import { ResettableErrorBoundary } from "@/components/ResettableErrorBoundary";
import { AccessibleElementChildren } from "@/components/rich/accessibleElement";
import { RichBodyText } from "@/components/rich/RichBodyText";
import { hasRichMath, RichMathBody } from "@/components/rich/RichMathBody";
import {
  spokenPrompt,
  suggestionToSend,
  wrapSuggestionMath,
} from "@/features/suggestions/model/promptMath";
import { Theme, useTheme } from "@/lib/theme/colors";
import { Space } from "@/lib/theme/space";
import { Type } from "@/lib/theme/type";
import { IconButton } from "@/ui/controls/IconButton";
import { IconSize } from "@/ui/icons/sizes";

type Props = {
  prompts: string[];
  onSelect: (prompt: string) => void;
};

/** The round grey button behind the chevron; its touch target stays 44 pt. */
const CHEVRON_WELL = 28;
/** Rounding in a measured width is no cut word. */
const CUT_SLACK = 1;

/**
 * Similar questions under the latest reply: up to three rows, one line each with a rule between
 * them, as a search page lists them (owner, 2027-01-01). A tap on the words asks the question. A
 * question too long for its line is cut, and a chevron at its end opens it in full; one that fits
 * has no chevron, as there is nothing more to show. VoiceOver reads each row whole, its maths in
 * words ("v sub f equals 36 km/h"), never the LaTeX source.
 *
 * The lines are a model's words drawn as maths, beside the reply's row rather than inside
 * it, so the row's boundary does not hold them: lines that cannot be drawn leave the reply
 * without questions, never reach the screen's boundary, which replaces the whole chat.
 */
export function RelatedPromptLines({ prompts, onSelect }: Props) {
  return (
    <ResettableErrorBoundary area="related_prompts" resetKey={prompts.join("\n")} fallback={null}>
      <RelatedPromptRows prompts={prompts} onSelect={onSelect} />
    </ResettableErrorBoundary>
  );
}

function RelatedPromptRows({ prompts, onSelect }: Props) {
  const theme = useTheme();
  const s = useMemo(() => makeStyles(theme), [theme]);

  const lines = prompts
    .map((prompt) => suggestionToSend(prompt))
    .filter((prompt): prompt is string => prompt !== null)
    .slice(0, 3);
  if (lines.length === 0) return null;
  return (
    <View style={s.wrap}>
      {lines.map((prompt, index) => (
        <View key={prompt}>
          {index > 0 ? <View testID="related-prompt-divider" style={s.divider} /> : null}
          <PromptRow prompt={prompt} onSelect={onSelect} s={s} theme={theme} />
        </View>
      ))}
    </View>
  );
}

type RowProps = {
  prompt: string;
  onSelect: (prompt: string) => void;
  s: ReturnType<typeof makeStyles>;
  theme: Theme;
};

function PromptRow({ prompt, onSelect, s, theme }: RowProps) {
  const { t } = useTranslation();
  const [cut, setCut] = useState(false);
  const [open, setOpen] = useState(false);
  const content = wrapSuggestionMath(prompt);
  const Line = hasRichMath(content) ? MathLine : WordsLine;
  return (
    <View style={s.row}>
      <Pressable
        accessibilityRole="button"
        accessibilityLabel={spokenPrompt(prompt)}
        onPress={() => onSelect(prompt)}
        style={({ pressed }) => [s.question, pressed && s.pressed]}
      >
        {/* The button's label reads the line; the line is not a stop of its own. */}
        <AccessibleElementChildren>
          <Line content={content} open={open} cut={cut} onCut={setCut} s={s} theme={theme} />
        </AccessibleElementChildren>
      </Pressable>
      {cut ? (
        <IconButton
          name={open ? "chevron-up" : "chevron-down"}
          size={IconSize.xs}
          color={theme.textSecondary}
          well={CHEVRON_WELL}
          expanded={open}
          accessibilityLabel={t(open ? "rich.collapse" : "rich.expand")}
          onPress={() => setOpen((was) => !was)}
        />
      ) : null}
    </View>
  );
}

type LineProps = {
  content: string;
  open: boolean;
  cut: boolean;
  onCut: (cut: boolean) => void;
  s: ReturnType<typeof makeStyles>;
  theme: Theme;
};

/** Words alone: the platform cuts them with its own ellipsis. Cut text reports one line, so an
 *  unseen copy, laid out in the same width, says how many the question needs. */
function WordsLine({ content, open, onCut, s }: LineProps) {
  return (
    <View>
      <RichBodyText
        testID="related-prompt-words"
        style={s.line}
        numberOfLines={open ? undefined : 1}
        ellipsizeMode="tail"
      >
        {content}
      </RichBodyText>
      <RichBodyText
        testID="related-prompt-measure"
        style={[s.line, s.measure]}
        accessible={false}
        accessibilityElementsHidden
        importantForAccessibility="no-hide-descendants"
        onTextLayout={(event) => onCut(event.nativeEvent.lines.length > 1)}
      >
        {content}
      </RichBodyText>
    </View>
  );
}

/** With drawn maths the line is a row of views, which no ellipsis reaches: it is clipped at the
 *  row's edge, with the mark after it. */
function MathLine({ content, open, cut, onCut, s, theme }: LineProps) {
  // The row's width and the line's: both are laid out in one pass, so each report reads the
  // other's latest, not the last render's.
  const measured = useRef({ room: 0, needed: 0 });
  const measure = (part: Partial<typeof measured.current>) => {
    const { room, needed } = Object.assign(measured.current, part);
    if (room > 0 && needed > 0) onCut(needed > room + CUT_SLACK);
  };
  if (open) {
    return <RichMathBody content={content} style={s.line} textColor={theme.text} selectable={false} />;
  }
  return (
    <View
      testID="related-prompt-math"
      style={s.mathLine}
      onLayout={(event) => measure({ room: event.nativeEvent.layout.width })}
    >
      <View style={s.clip}>
        <RichMathBody
          content={content}
          style={s.line}
          textColor={theme.text}
          selectable={false}
          onOneLineWidth={(needed) => measure({ needed })}
        />
      </View>
      {cut ? <Text style={s.line}>…</Text> : null}
    </View>
  );
}

function makeStyles(theme: Theme) {
  return StyleSheet.create({
    wrap: {
      marginHorizontal: Space.md,
      marginVertical: Space.xs,
    },
    divider: {
      height: StyleSheet.hairlineWidth,
      backgroundColor: theme.border,
    },
    row: {
      flexDirection: "row",
      alignItems: "center",
      gap: Space.sm,
    },
    question: {
      flex: 1,
      minHeight: Space.minTouch,
      justifyContent: "center",
      paddingVertical: Space.sm,
    },
    pressed: {
      backgroundColor: theme.pressed,
    },
    line: {
      ...Type.secondary,
      color: theme.text,
    },
    measure: {
      position: "absolute",
      left: 0,
      right: 0,
      opacity: 0,
    },
    mathLine: {
      flexDirection: "row",
      alignItems: "center",
    },
    clip: {
      flexShrink: 1,
      overflow: "hidden",
    },
  });
}
