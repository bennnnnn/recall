import { useMemo, useState } from "react";
import { Pressable, StyleSheet, Text, View } from "react-native";

import { CodeBlock } from "@/components/markdown/CodeBlock";
import { AccessibleElementChildren } from "@/components/rich/accessibleElement";
import { ChipText } from "@/components/rich/ChipText";
import { richTextLabel } from "@/components/rich/RichMathBody";
import { useFenceRefused } from "@/components/rich/useFenceRefused";
import {
  inlineCodeTextStyle,
  PARAGRAPH_GAP,
} from "@/components/markdown/markdownContentStyles";
import { notifySuccess, notifyWarning, selection } from "@/lib/haptics";
import i18n from "@/lib/i18n";
import { quizBody } from "@/lib/lesson/cardBody";
import {
  explanationParts,
  type LooseQuiz,
  optionLetter,
  type QuizFence,
} from "@/lib/lesson/lessonFences";
import { type QuizAttempt, quizAttempt, saveQuizAttempt } from "@/lib/lesson/quizAttempts";
import { Radius } from "@/lib/theme/radius";
import { Space } from "@/lib/theme/space";
import { type Theme, useTheme } from "@/lib/theme/colors";
import { Type, Weight } from "@/lib/theme/type";
import { Button } from "@/ui/controls/Button";
import { useLiveAnnouncement } from "@/ui/hooks/useLiveAnnouncement";
import { useMathSpeechWords } from "@/lib/math/speechWords";

type Props = { content: string };

/** A quiz is JSON: text in its place, or JSON the card cannot read, is a refused fence. */
const QUIZ_BODY = { json: true };

/** "Exercise 1": the code, pick an option, check it, see why. Nothing is sent to the chat. */
export function QuizCard({ content }: Props) {
  const theme = useTheme(); useMathSpeechWords(); // Its labels say maths in the app's language.
  const s = useMemo(() => makeStyles(theme), [theme]);
  const body = useMemo(() => quizBody(content), [content]);
  const quiz = body?.kind === "card" ? body.card : null;
  useFenceRefused("quiz", content, body !== null && quiz === null, QUIZ_BODY);
  const [attempt, setAttempt] = useState<QuizAttempt>(
    () => quizAttempt(content) ?? { picked: null, checked: false },
  );
  // The verdict of a check made here, not one restored when the card scrolls back in.
  const [verdict, setVerdict] = useState<string | null>(null);
  // Each check remounts the result, so TalkBack's live region speaks every one.
  const [checks, setChecks] = useState(0);
  useLiveAnnouncement(verdict);

  if (!quiz) {
    if (body?.kind === "plain") {
      return (
        <ChipText style={[s.explanation, s.plain]} chip={s.chip}>
          {body.text}
        </ChipText>
      );
    }
    return body?.kind === "loose" ? <LooseQuizCard quiz={body.loose} s={s} /> : null;
  }

  if (quiz.plain) return <PlainQuestion quiz={quiz} s={s} />;

  const save = (next: QuizAttempt) => {
    saveQuizAttempt(content, next);
    setAttempt(next);
  };
  const pick = (index: number) => {
    selection();
    // The result shown stays: taken away, the card shrank about 185 pt and the options moved
    // under the finger (QA walk, 2026-12-02). The verdict clears, so VoiceOver hears the next.
    setVerdict(null);
    save({ picked: index, checked: false, lastChecked: attempt.checked ? attempt.picked : attempt.lastChecked });
  };
  const check = () => {
    if (attempt.picked === null) return;
    if (attempt.picked === quiz.answer) notifySuccess();
    else notifyWarning();
    save({ ...attempt, checked: true, lastChecked: attempt.picked });
    setChecks((n) => n + 1);
    setVerdict(i18n.t(attempt.picked === quiz.answer ? "rich.quiz_correct" : "rich.quiz_wrong"));
  };
  const shown = attempt.checked ? attempt.picked : (attempt.lastChecked ?? null);
  const correct = shown === quiz.answer;
  const stale = !attempt.checked && shown !== null;

  return (
    <View style={s.card} testID="quiz-card">
      <QuizHeader quiz={quiz} s={s} />
      <View accessibilityRole="radiogroup">
        {quiz.options.map((option, index) => {
          const picked = attempt.picked === index;
          return (
            <Pressable
              key={`${index}:${option}`}
              onPress={() => pick(index)}
              accessibilityRole="radio"
              accessibilityState={{ checked: picked }}
              // The option's words, maths read as words: TalkBack takes none from a
              // focusable child, so the radio must say them itself.
              accessibilityLabel={richTextLabel(option)}
              style={({ pressed }) => [s.option, pressed && s.pressed]}
            >
              <View style={[s.radio, picked && s.radioPicked]}>
                {picked ? <View style={s.radioDot} /> : null}
              </View>
              <AccessibleElementChildren>
                <ChipText style={s.optionText} chip={s.chip}>
                  {option}
                </ChipText>
              </AccessibleElementChildren>
            </Pressable>
          );
        })}
      </View>
      <Button
        title={i18n.t("rich.quiz_check")}
        onPress={check}
        disabled={attempt.picked === null || attempt.checked}
      />
      {shown !== null ? (
        <QuizResult key={checks} correct={correct} stale={stale} explanation={quiz.explanation} s={s} />
      ) : null}
    </View>
  );
}

/** The verdict and why; faded, and hidden from screen readers, when it is an earlier pick's. */
function QuizResult({
  correct,
  stale,
  explanation,
  s,
}: {
  correct: boolean;
  stale: boolean;
  explanation: string;
  s: Styles;
}) {
  return (
    <View
      style={[s.result, stale && s.stale]}
      accessibilityLiveRegion="polite"
      accessibilityElementsHidden={stale}
      importantForAccessibility={stale ? "no-hide-descendants" : "auto"}
      testID="quiz-result"
    >
      <Text style={s.verdict}>{correct ? i18n.t("rich.quiz_correct") : i18n.t("rich.quiz_wrong")}</Text>
      <Explanation text={explanation} s={s} />
    </View>
  );
}

/**
 * A problem to try, answered in the chat: the question in bold and each option on a line of
 * its own, lettered as the user may name it. No badge, no Check answer, and never the
 * explanation, which gives the answer away.
 */
function PlainQuestion({ quiz, s }: { quiz: QuizFence; s: Styles }) {
  return (
    <View style={s.plainQuestion} testID="quiz-question">
      <ChipText style={s.plainQuestionText} chip={s.chip}>
        {quiz.question}
      </ChipText>
      {quiz.code ? <CodeBlock code={quiz.code} lang={quiz.codeLang} /> : null}
      {quiz.options.map((option, index) => (
        <ChipText key={`${index}:${option}`} style={s.optionText} chip={s.chip}>
          {`${optionLetter(index)} ${option}`}
        </ChipText>
      ))}
    </View>
  );
}

/**
 * A quiz whose fence did not parse: the question and lettered options as text,
 * and the explanation behind "Show answer" so the exercise still works.
 */
function LooseQuizCard({ quiz, s }: { quiz: LooseQuiz; s: Styles }) {
  const [shown, setShown] = useState(false);
  return (
    <View style={s.card} testID="quiz-card-text">
      <QuizHeader quiz={quiz} s={s} />
      {quiz.options.map((option, index) => (
        <ChipText key={`${index}:${option}`} style={s.optionText} chip={s.chip}>
          {`${optionLetter(index)} ${option}`}
        </ChipText>
      ))}
      {quiz.explanation && !shown ? (
        <Button
          title={i18n.t("rich.quiz_show_answer")}
          variant="secondary"
          onPress={() => setShown(true)}
        />
      ) : null}
      {quiz.explanation && shown ? (
        <View style={s.result} accessibilityLiveRegion="polite">
          <Explanation text={quiz.explanation} s={s} />
        </View>
      ) : null}
    </View>
  );
}

/** The "Exercise 1" badge, the question and the code it asks about. */
function QuizHeader({
  quiz,
  s,
}: {
  quiz: Pick<LooseQuiz, "label" | "question" | "code" | "codeLang">;
  s: Styles;
}) {
  return (
    <>
      {quiz.label ? (
        <View style={s.badge}>
          <Text style={s.badgeText}>{quiz.label}</Text>
        </View>
      ) : null}
      {quiz.question ? (
        <ChipText style={s.question} chip={s.chip}>
          {quiz.question}
        </ChipText>
      ) : null}
      {quiz.code ? <CodeBlock code={quiz.code} lang={quiz.codeLang} /> : null}
    </>
  );
}

/** Prose with any fenced code drawn as a code block. */
function Explanation({ text, s }: { text: string; s: Styles }) {
  return (
    <>
      {explanationParts(text).map((part, index) =>
        part.kind === "code" ? (
          <CodeBlock key={index} code={part.code} lang={part.lang} />
        ) : (
          <ChipText key={index} style={s.explanation} chip={s.chip}>
            {part.text}
          </ChipText>
        ),
      )}
    </>
  );
}

type Styles = ReturnType<typeof makeStyles>;

function makeStyles(t: Theme) {
  return StyleSheet.create({
    card: {
      marginBottom: PARAGRAPH_GAP,
      paddingHorizontal: Space.md,
      paddingTop: Space.md,
      paddingBottom: Space.lg,
      gap: Space.sm,
      borderRadius: Radius.card,
      borderWidth: StyleSheet.hairlineWidth,
      borderColor: t.border,
      backgroundColor: t.surface,
    },
    // "Exercise 1", a soft pill in the brand tint.
    badge: {
      alignSelf: "flex-start",
      paddingHorizontal: Space.sm,
      paddingVertical: Space.xxs,
      borderRadius: Radius.full,
      backgroundColor: t.accentLight,
    },
    badgeText: { ...Type.secondary, ...Weight.semibold, color: t.accentDark },
    question: { ...Type.body, ...Weight.semibold, color: t.text },
    option: {
      flexDirection: "row",
      alignItems: "center",
      gap: Space.sm,
      minHeight: Space.minTouch,
      paddingVertical: Space.xxs,
    },
    pressed: { opacity: 0.6 },
    radio: {
      width: 22,
      height: 22,
      borderRadius: Radius.full,
      borderWidth: 1.5,
      borderColor: t.textSecondary,
      alignItems: "center",
      justifyContent: "center",
    },
    // The accent, beside the card's Check answer button, not black.
    radioPicked: { borderColor: t.primary, backgroundColor: t.primary },
    radioDot: {
      width: 8,
      height: 8,
      borderRadius: Radius.full,
      backgroundColor: t.onPrimary,
    },
    optionText: { flex: 1, ...Type.body, color: t.text },
    // The same pill as inline code in replies.
    chip: inlineCodeTextStyle(t),
    // The verdict and why, in a gray panel under the button.
    result: {
      gap: Space.sm,
      padding: Space.md,
      borderRadius: Radius.xl,
      backgroundColor: t.surfaceAlt,
    },
    stale: { opacity: 0.4 },
    verdict: { ...Type.body, ...Weight.bold, color: t.text },
    explanation: { ...Type.body, color: t.text },
    plain: { marginBottom: PARAGRAPH_GAP },
    // A problem to try: prose in the reply, not a card.
    plainQuestion: { marginBottom: PARAGRAPH_GAP, gap: Space.xs },
    plainQuestionText: { ...Type.body, ...Weight.bold, color: t.text, marginBottom: Space.xxs },
  });
}
