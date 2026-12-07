import { type ReactNode, useEffect, useMemo, useState } from "react";
import { Pressable, StyleSheet, Text, View } from "react-native";
import { useRouter } from "expo-router";
import { useTranslation } from "react-i18next";

import { Icon } from "@/ui/icons/Icon";
import { useAuth } from "@/contexts/AuthContext";
import { useActionFeedbackOptional } from "@/contexts/actionFeedbackCore";
import { useTodos } from "@/features/todos/context/TodosContext";
import { dueOfTodo } from "@/features/todos/model/dueDate";
import { overdueLabel } from "@/features/home/model/overdueLabel";
import type { Todo } from "@/lib/api";
import { useTodosActions } from "@/features/todos/hooks/useTodosActions";
import { homeGreeting } from "@/features/home/model/homeWelcome";
import { homeOnScreen } from "@/features/home/model/homeOnScreen";
import { useHomeStarters } from "@/features/home/model/homeStarters";
import { HomeStarters } from "@/features/home/components/HomeStarters";
import { useComposerDraftApiOptional } from "@/features/chat/context/ComposerDraftContext";
import { useKeyboardHeight } from "@/ui/hooks/useKeyboardHeight";
import { firstOverdueHomeTodo } from "@/features/todos/model/homeUrgentTodos";
import { tap } from "@/lib/haptics";
import { Radius } from "@/lib/theme/radius";
import { Space } from "@/lib/theme/space";
import { Theme, useTheme, withAlpha } from "@/lib/theme/colors";
import { IconSize } from "@/ui/icons/sizes";
import { Type, Weight } from "@/lib/theme/type";

/** A press this soon after a card appears is the tail of a tap on the card before it. */
const FRESH_CARD_MS = 600;

function OverdueReminderRow({
  todo,
  onLater,
  onDone,
  styles: s,
  theme,
}: {
  todo: Todo;
  onLater: (todoId: string) => void;
  onDone: (todoId: string) => void;
  styles: ReturnType<typeof makeStyles>;
  theme: Theme;
}) {
  const { t } = useTranslation();
  const router = useRouter();
  const day = dueOfTodo(todo);
  const due = day ? overdueLabel(day) : null;
  // Done shows the next overdue reminder in this card's place: a second tap of a double
  // tap would land on it, a to-do the user never saw. The row is keyed by its to-do, so a
  // new one mounts afresh and ignores presses for a moment.
  const [shownAt] = useState(() => Date.now());
  const settled = () => Date.now() - shownAt >= FRESH_CARD_MS;

  // A gentle card: a small dot says it is late, the words say when it was due, and the two
  // things one does with a late reminder sit beside them. The three are siblings, so a
  // screen reader reaches each (an accessible Pressable folds its children into one on iOS).
  return (
    <View style={s.urgentCard} testID="home-overdue-card">
      <Pressable
        style={({ pressed }) => [s.urgentOpen, pressed && s.pressed]}
        onPress={() => {
          tap();
          // Same target as a due-reminder push: Schedule with the row lit up.
          router.push({ pathname: "/todos", params: { highlight: todo.id } });
        }}
        accessibilityRole="button"
        accessibilityLabel={due ? `${todo.content}. ${due}` : todo.content}
      >
        <View style={[s.urgentDot, { backgroundColor: theme.warning }]} />
        <View style={s.urgentMain}>
          <Text style={s.urgentTitle} numberOfLines={2}>
            {todo.content}
          </Text>
          {due ? (
            <Text style={s.urgentDue} numberOfLines={1}>
              {due}
            </Text>
          ) : null}
        </View>
      </Pressable>
      <Pressable
        style={s.urgentLater}
        hitSlop={Space.xs}
        onPress={() => {
          if (!settled()) return;
          tap();
          onLater(todo.id);
        }}
        accessibilityRole="button"
        accessibilityLabel={t("chat.home.reminder_later")}
      >
        <Text style={s.urgentLaterText}>{t("chat.home.reminder_later")}</Text>
      </Pressable>
      <Pressable
        style={({ pressed }) => [s.urgentDone, pressed && s.pressed]}
        hitSlop={Space.xs}
        onPress={() => {
          if (!settled()) return;
          tap();
          onDone(todo.id);
        }}
        accessibilityRole="button"
        accessibilityLabel={t("chat.home.reminder_done")}
      >
        <Icon name="check" size={IconSize.xxs} color={theme.primary} />
        <Text style={s.urgentDoneText}>{t("chat.home.reminder_done")}</Text>
      </Pressable>
    </View>
  );
}

type Props = {
  /** The composer holds a draft: the empty-chat canvas stays clear. The chat passes it. */
  composerActive: boolean;
  /** What sits at the foot of the home, above the composer: the chat's last-chat card. */
  footer?: ReactNode;
  /** Opens the scanner, for the first-run starter that does. */
  onScan?: () => void;
};

export function HomeContent({ composerActive, footer, onScan }: Props) {
  const theme = useTheme();
  const s = useMemo(() => makeStyles(theme), [theme]);
  const { t } = useTranslation();
  const feedback = useActionFeedbackOptional();
  const { user, token } = useAuth();
  const {
    todos,
    getTodos,
    setTodos,
    refresh,
    isCurrentSession,
    markSeenIds,
    loading: todosLoading,
    remindersReady,
    homeNudgeDismissed,
    dismissReminderNudge,
    now,
  } = useTodos();
  // Done is the same change Schedule's own tick makes: tracked, so a list read cannot undo it,
  // put back with an error when the save fails, and the server's row applied when it lands.
  const { handleMarkDone } = useTodosActions({
    token, userId: user?.id, todos, getTodos, isCurrentSession, markSeenIds, setTodos, refresh,
  });

  const overdueTodo = useMemo(() => {
    // Wait until todos + nudge-state are in sync. Silent refreshes used to paint
    // red urgent cards for a frame before persisted dismissals caught up.
    if (todosLoading || !remindersReady) return undefined;
    // `now` moves on as reminders go out and fall due: one that does while the app is open
    // shows here, at the to-do's notify_at, as push and the phone's alert do.
    return firstOverdueHomeTodo(todos, homeNudgeDismissed, now);
  }, [
    todos,
    todosLoading,
    remindersReady,
    homeNudgeDismissed,
    now,
  ]);

  // A first run's ways to begin; out of the way while the keyboard is up for the user's own words.
  const starters = useHomeStarters();
  const keyboardUp = useKeyboardHeight(starters.shown) > 0;
  const draft = useComposerDraftApiOptional();

  // While the home is up, the composer asks ("Ask Recall") instead of "Reply to Recall".
  useEffect(() => {
    homeOnScreen.set(true);
    return () => homeOnScreen.set(false);
  }, []);

  // Once typing begins, leave the empty-chat canvas clear and focused.
  if (composerActive) return null;

  const { hello, question } = homeGreeting(user?.name);
  // Pinned near the top, left-aligned: centred in the free space, the greeting moved when
  // the keyboard opened and read like a splash screen.
  return (
    <View style={s.wrap}>
      <View style={s.greeting} accessible accessibilityRole="header" accessibilityLabel={`${hello}. ${question}`}>
        <Text style={s.hello}>{hello}</Text>
        <Text style={s.question} textBreakStrategy="balanced" lineBreakStrategyIOS="standard">
          {question}
        </Text>
      </View>

      {overdueTodo ? (
        <OverdueReminderRow
          todo={overdueTodo}
          key={overdueTodo.id}
          onLater={(id) => {
            void dismissReminderNudge(id);
            feedback?.info(t("chat.home.reminder_later_toast"), { icon: "clock" });
          }}
          // Its toast ("Marked as done") is the action's own, the same as on To-do.
          onDone={(id) => void handleMarkDone([id])}
          styles={s}
          theme={theme}
        />
      ) : null}
      {starters.shown && !keyboardUp && draft ? (
        <HomeStarters onScan={onScan} onAsk={(text) => draft.setInput(text)} onHide={starters.hide} />
      ) : null}
      {footer}
    </View>
  );
}

function makeStyles(t: Theme) {
  return StyleSheet.create({
    // The whole empty chat, so the last chat can sit at its foot, above the composer.
    wrap: { flex: 1, width: "100%", paddingHorizontal: Space.gutter, gap: Space.sm },
    greeting: { paddingTop: Space.xl, marginBottom: Space.xs },
    hello: { ...Type.greeting, color: t.primary },
    question: { ...Type.greeting, color: t.textTertiary },
    urgentCard: {
      flexDirection: "row",
      alignItems: "center",
      gap: Space.xs,
      marginTop: Space.xs,
      backgroundColor: t.surface,
      borderRadius: Radius.lg,
      borderWidth: StyleSheet.hairlineWidth,
      borderColor: t.border,
      paddingLeft: Space.md,
      paddingRight: Space.sm,
      paddingVertical: Space.sm,
    },
    urgentOpen: { flex: 1, flexDirection: "row", alignItems: "center", gap: Space.sm, minHeight: Space.minTouch },
    pressed: { opacity: 0.85 },
    urgentDot: { width: 8, height: 8, borderRadius: Radius.full },
    urgentMain: { flex: 1, gap: 2 },
    urgentTitle: { ...Type.body, ...Weight.semibold, color: t.text },
    urgentDue: { ...Type.caption, color: t.textSecondary },
    urgentLater: { paddingHorizontal: Space.xs, minHeight: Space.minTouch, justifyContent: "center" },
    urgentLaterText: { ...Type.secondary, color: t.textSecondary },
    urgentDone: {
      flexDirection: "row",
      alignItems: "center",
      gap: Space.xxs,
      paddingHorizontal: Space.sm,
      paddingVertical: Space.xs,
      borderRadius: Radius.full,
      backgroundColor: withAlpha(t.primary, 0.07),
    },
    urgentDoneText: { ...Type.secondary, ...Weight.semibold, color: t.primary },
  });
}
