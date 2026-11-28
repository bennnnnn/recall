import { type ReactNode, useEffect, useMemo } from "react";
import { Pressable, StyleSheet, Text, View } from "react-native";
import { useRouter } from "expo-router";
import { useTranslation } from "react-i18next";

import { Icon } from "@/ui/icons/Icon";
import { useAuth } from "@/contexts/AuthContext";
import { useTodos } from "@/features/todos/context/TodosContext";
import { dueOfTodo } from "@/features/todos/model/dueDate";
import { overdueLabel } from "@/features/home/model/overdueLabel";
import { api, type Todo } from "@/lib/api";
import { homeGreeting } from "@/features/home/model/homeWelcome";
import { homeOnScreen } from "@/features/home/model/homeOnScreen";
import { firstOverdueHomeTodo } from "@/features/todos/model/homeUrgentTodos";
import { tap } from "@/lib/haptics";
import { Radius } from "@/lib/radius";
import { Space } from "@/lib/space";
import { Theme, useTheme, withAlpha } from "@/lib/theme";
import { IconSize } from "@/ui/icons/sizes";
import { Type, Weight } from "@/lib/type";

function OverdueReminderRow({
  todo,
  onLater,
  onDone,
  styles: s,
  theme,
}: {
  todo: Todo;
  onLater: (todoId: string) => void;
  onDone: (todo: Todo) => void;
  styles: ReturnType<typeof makeStyles>;
  theme: Theme;
}) {
  const { t } = useTranslation();
  const router = useRouter();
  const day = dueOfTodo(todo);
  const due = day ? overdueLabel(day) : null;

  // A gentle card: a small dot says it is late, the words say when it was due, and the two
  // things one does with a late reminder sit on the card. The tap opens it on Schedule.
  return (
    <Pressable
      style={({ pressed }) => [s.urgentCard, pressed && s.pressed]}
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
      <Pressable
        style={s.urgentLater}
        hitSlop={Space.xs}
        onPress={() => {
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
          tap();
          onDone(todo);
        }}
        accessibilityRole="button"
        accessibilityLabel={t("chat.home.reminder_done")}
      >
        <Icon name="check" size={IconSize.xxs} color={theme.primary} />
        <Text style={s.urgentDoneText}>{t("chat.home.reminder_done")}</Text>
      </Pressable>
    </Pressable>
  );
}

type Props = {
  /** The composer holds a draft: the empty-chat canvas stays clear. The chat passes it. */
  composerActive: boolean;
  /** What sits at the foot of the home, above the composer: the chat's last-chat card. */
  footer?: ReactNode;
};

export function HomeContent({ composerActive, footer }: Props) {
  const theme = useTheme();
  const s = useMemo(() => makeStyles(theme), [theme]);
  const { user, token } = useAuth();
  const {
    todos,
    setTodos,
    refresh,
    loading: todosLoading,
    remindersReady,
    homeNudgeDismissed,
    dismissReminderNudge,
    now,
  } = useTodos();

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
          onLater={(id) => void dismissReminderNudge(id)}
          onDone={(todo) => {
            if (!token) return;
            // Off the home at once; the list is read again either way, so a failed save
            // brings the reminder back rather than hiding it.
            setTodos((rows) => rows.map((row) => (row.id === todo.id ? { ...row, checked: true } : row)));
            void api
              .updateTodo(token, todo.id, { checked: true })
              .catch(() => undefined)
              .finally(() => void refresh({ silent: true, force: true }));
          }}
          styles={s}
          theme={theme}
        />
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
      gap: Space.sm,
      marginTop: Space.xs,
      backgroundColor: t.surface,
      borderRadius: Radius.lg,
      borderWidth: StyleSheet.hairlineWidth,
      borderColor: t.border,
      paddingLeft: Space.md,
      paddingRight: Space.sm,
      paddingVertical: Space.sm,
    },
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
