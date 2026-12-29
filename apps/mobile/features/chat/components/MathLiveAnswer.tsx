import { memo, useMemo, type ReactNode } from "react";
import { ScrollView, StyleSheet, useWindowDimensions, View } from "react-native";
import { useTranslation } from "react-i18next";

import { ResettableErrorBoundary } from "@/components/ResettableErrorBoundary";
import { reportMathDraftCrash } from "@/lib/sentry";
import { AccessibleElementChildren } from "@/components/rich/accessibleElement";
import { useFlashWhenClipped } from "@/components/rich/clippedScroll";
import { MathText, mathHeight } from "@/components/rich/MathText";
import { calculatorTones } from "@/features/chat/components/calculatorTones";
import { PAD_DRAFT_SIZE } from "@/features/chat/components/mathDraftSize";
import { COMPOSER_CONTROL_SIZE } from "@/features/chat/model/composerLogic";
import { useServerMathAnswer } from "@/features/chat/hooks/useServerMathAnswer";
import { useUnfinishedDraft } from "@/features/chat/hooks/useUnfinishedDraft";
import { liveAnswer } from "@/lib/math/live/answer";
import { spokenFormula } from "@/lib/math/spokenFormula";
import { Space } from "@/lib/theme/space";
import { useTheme } from "@/lib/theme/colors";
import { Icon } from "@/ui/icons/Icon";
import { IconSize } from "@/ui/icons/sizes";

/**
 * The answer's height, which the row of buttons under the draft takes from the moment the math
 * keyboard opens, answer or not, so nothing on the page moves between keys (`3+1×` has none,
 * `3+1×2` has one); it is tall enough for a stacked fraction.
 */
export const MATH_LIVE_ANSWER_HEIGHT = 72;

const ANSWER_SIZE = PAD_DRAFT_SIZE;
/** A ± draft writes its branches out side by side, and a stacked one still fits the row. */
const BRANCH_SIZE = 20;

/**
 * Whether `latex` at `size`, as `MathText` lays it out and the system text size scales it, is no
 * taller than the row that clips it.
 */
const fitsRow = (latex: string, size: number, fontScale: number): boolean =>
  mathHeight(latex, size) * fontScale <= MATH_LIVE_ANSWER_HEIGHT;

/** `size`, or the smaller one at which the system text size leaves `latex` inside the row. */
function sizeInRow(latex: string, size: number, fontScale: number): number {
  if (size > BRANCH_SIZE || fitsRow(latex, size, fontScale)) return size;
  return (size * MATH_LIVE_ANSWER_HEIGHT) / (mathHeight(latex, size) * fontScale);
}

/** A value at the answer's size that the system text size grows past the row it fits at 1×. */
function grownPastRow(latex: string, fontScale: number): boolean {
  const height = mathHeight(latex, ANSWER_SIZE);
  return height * fontScale > Math.max(MATH_LIVE_ANSWER_HEIGHT, height);
}

/**
 * While the math keyboard is open the composer opens full height, as its expand control
 * would: the draft at the top, its answer at the bottom.
 */
export const mathCardStyles = StyleSheet.create({
  // The field fills the card's height, so the draft starts at its top, not by the buttons.
  field: { alignSelf: "stretch", justifyContent: "flex-start" },
  // Where + stood beside the answer, so the answer sits in the row's middle.
  answerBalance: { width: COMPOSER_CONTROL_SIZE },
  controlsRow: { gap: Space.xxs },
  unseen: { display: "none" },
});

/**
 * The answer's sideways scroll, one per answer shown (its caller keys it): wider than the row,
 * its bar shows once, so a cut edge reads as more to see, again for each new wide answer.
 */
function AnswerScroll({ children }: { children: ReactNode }) {
  const flash = useFlashWhenClipped();
  return (
    <ScrollView
      {...flash}
      // The row's View is the one screen-reader stop; on Android a scroll view would be another.
      accessible={false}
      importantForAccessibility="no"
      horizontal
      showsHorizontalScrollIndicator
      bounces={false}
      keyboardShouldPersistTaps="handled"
      style={styles.scroll}
      contentContainerStyle={styles.content}
    >
      {children}
    </ScrollView>
  );
}

/**
 * At the bottom of the composer while the math keyboard is open, in the row's middle: the
 * draft's value as each key lands (`= 5` for `3+1×2`, `= undefined` for `1÷0`, both branches
 * of `2±1`), worked on the phone (`lib/math/live/answer.ts`), and for a draft with letters, an
 * equation or calculus the server's, a moment later (`x = \pm 2` for `x²=4`); in the green
 * accent whatever accent the app wears. A draft left unfinished (`4+`) shows a red warning sign. An answer wider than the row scrolls sideways.
 */
export const MathLiveAnswer = memo(function MathLiveAnswer(props: LiveAnswerProps) {
  // A value the row cannot draw shows no value in the same place (the row keeps its height and
  // Send its side); Send still asks the server.
  const empty = (
    <>
      <View style={mathCardStyles.answerBalance} />
      <View style={styles.line} testID="math-live-answer-none" />
    </>
  );
  return (
    <ResettableErrorBoundary area="math_draft" resetKey={props.input} fallback={empty} report={reportMathDraftCrash}>
      <LiveAnswerRow {...props} />
    </ResettableErrorBoundary>
  );
});

type LiveAnswerProps = {
  input: string;
  token?: string | null;
  isOffline?: boolean;
};

/** A longer line than this from the server takes the smaller size, so more of it is in view. */
const LONG_LATEX = 28;

/** The answers that are words, in the app's language. */
const WORDED = {
  all_real: "chat.math_live_all_real",
  infinite: "chat.math_live_infinite",
  no_solution: "chat.math_live_no_solution",
  no_real_solution: "chat.math_live_no_real_solution",
  true: "chat.math_live_true",
  false: "chat.math_live_false",
} as const;

/** The draft's answer: the phone's own for a calculation of numbers, else the server's. */
function useDraftAnswer({ input, token = null, isOffline = false }: LiveAnswerProps) {
  const { t } = useTranslation();
  const undefinedWord = t("chat.math_live_undefined");
  const own = useMemo(() => liveAnswer(input, undefinedWord), [input, undefinedWord]);
  const served = useServerMathAnswer(input, token, own === null && !isOffline);
  return useMemo(() => {
    if (own) return own;
    if (!served?.kind) return null;
    if (served.kind === "value") {
      return { latex: served.latex, signed: served.latex.length > LONG_LATEX, spoken: spokenFormula(served.latex), short: undefined };
    }
    const words = t(WORDED[served.kind]);
    return { latex: `\\text{${words}}`, signed: true, spoken: words, short: undefined };
  }, [own, served, t]);
}

function LiveAnswerRow(props: LiveAnswerProps) {
  const { t } = useTranslation();
  const theme = useTheme();
  const answer = useDraftAnswer(props);
  const unfinished = useUnfinishedDraft(props.input) && !answer;
  const spoken = answer ? t("chat.math_live_answer_a11y", { value: answer.spoken }) : undefined;
  const color = calculatorTones(theme).primary;
  const { fontScale } = useWindowDimensions();
  // A value a larger system text size makes too tall for the row (`\frac{1}{3}` at 1.3) takes the
  // smaller size, as ± branches always do; at the standard size the row is drawn for it.
  const size = answer?.signed || (answer && grownPastRow(answer.latex, fontScale)) ? BRANCH_SIZE : ANSWER_SIZE;
  // Branches that echo a tall draft (a fraction in a fraction) show their values alone, when
  // those are lower: at a large text size even a fraction's values may not fit.
  const latex = useMemo((): string | null => {
    if (!answer) return null;
    if (!answer.short || fitsRow(answer.latex, size, fontScale)) return answer.latex;
    return mathHeight(answer.short, size) < mathHeight(answer.latex, size) ? answer.short : answer.latex;
  }, [answer, size, fontScale]);
  return (
    <>
      <View style={mathCardStyles.answerBalance} />
      <View
        style={styles.line}
        testID="math-live-answer"
        accessible={answer != null || unfinished}
        accessibilityLabel={unfinished ? t("chat.math_live_unfinished") : spoken}
      >
        {unfinished ? <Icon name="warning" size={IconSize.lg} color={theme.danger} testID="math-live-unfinished" /> : null}
        {latex ? (
          <AccessibleElementChildren>
            <AnswerScroll key={latex}>
              <MathText latex={latex} textColor={color} fontSize={sizeInRow(latex, size, fontScale)} />
            </AnswerScroll>
          </AccessibleElementChildren>
        ) : null}
      </View>
    </>
  );
}

const styles = StyleSheet.create({
  line: {
    flex: 1,
    height: MATH_LIVE_ANSWER_HEIGHT,
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    paddingHorizontal: Space.sm,
    overflow: "hidden",
  },
  // Centred while the answer fits the row; wider, it scrolls from its start.
  content: { flexGrow: 1, alignItems: "center", justifyContent: "center" },
  // The row's full height, so a tall answer is centred in it and the flashed bar stays in view.
  scroll: { alignSelf: "stretch" },
});
