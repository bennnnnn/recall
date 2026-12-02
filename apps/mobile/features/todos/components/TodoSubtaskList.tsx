import { useEffect, useMemo, useRef, useState } from "react";
import { Pressable, StyleSheet, Text, TextInput, View, type TextInputInstance } from "react-native";
import { useTranslation } from "react-i18next";

import { emptySubtaskDraft, MAX_SUBTASKS, type SubtaskDraft } from "@/features/todos/model/subtasks";
import { selection } from "@/lib/haptics";
import { Space } from "@/lib/theme/space";
import { type Theme, useTheme } from "@/lib/theme/colors";
import { Type } from "@/lib/theme/type";
import { Icon } from "@/ui/icons/Icon";
import { IconSize } from "@/ui/icons/sizes";

type Props = {
  items: SubtaskDraft[];
  onChange: (items: SubtaskDraft[]) => void;
  /** Off: the lines are read only (a completed to-do's page). */
  editable?: boolean;
  /** The checkbox ticks a line (the to-do's page); off, it is a plain mark (a new to-do). */
  tickable?: boolean;
  /** The line to put the cursor in, once it is drawn (a line just added). */
  focusKey?: string | null;
  /** A tick, told to the caller (a saved line's tick saves at once); without it, a tick is an edit. */
  onTick?: (item: SubtaskDraft) => void;
};

/**
 * A to-do's checklist, edited in place: each line a mark, its words and a remove button.
 * Return in a line starts the next one under it, as a list in a notes app does, up to
 * `MAX_SUBTASKS`; removing the last words of a line leaves it to be dropped on save.
 */
export function TodoSubtaskList({ items, onChange, editable = true, tickable = false, focusKey = null, onTick }: Props) {
  const { t } = useTranslation();
  const C = useTheme();
  const s = useMemo(() => makeStyles(C), [C]);
  const inputs = useRef(new Map<string, TextInputInstance>());
  const [focus, setFocus] = useState<string | null>(focusKey);
  // The parent names a line to focus (one its own button added): taken once, when it names a
  // new one. Taken on every render, it pulled the cursor back from the line Return made.
  const [askedFocus, setAskedFocus] = useState(focusKey);
  if (focusKey !== askedFocus) {
    setAskedFocus(focusKey);
    if (focusKey) setFocus(focusKey);
  }

  // On the next frame, once the new line is drawn.
  useEffect(() => {
    if (!focus) return;
    const frame = requestAnimationFrame(() => inputs.current.get(focus)?.focus());
    return () => cancelAnimationFrame(frame);
  }, [focus]);

  const update = (key: string, change: Partial<SubtaskDraft>) =>
    onChange(items.map((item) => (item.key === key ? { ...item, ...change } : item)));

  const addAfter = (key: string) => {
    // Return on a blank line starts no other: held down, it made a column of empty ones.
    if (!items.find((item) => item.key === key)?.content.trim()) return;
    if (items.length >= MAX_SUBTASKS) return;
    const line = emptySubtaskDraft();
    const at = items.findIndex((item) => item.key === key);
    const next = [...items];
    next.splice(at + 1, 0, line);
    onChange(next);
    setFocus(line.key);
  };

  return (
    <View style={s.list}>
      {items.map((item) => (
        <View key={item.key} style={s.line}>
          <SubtaskMark
            item={item}
            tickable={tickable}
            editable={editable}
            onTick={() => {
              if (onTick) onTick(item);
              else update(item.key, { checked: !item.checked });
            }}
          />
          {editable ? (
            <TextInput
              ref={(node) => {
                if (node) inputs.current.set(item.key, node);
                else inputs.current.delete(item.key);
              }}
              style={[s.text, item.checked && s.done]}
              value={item.content}
              onChangeText={(content) => update(item.key, { content })}
              onFocus={() => setFocus(item.key)}
              placeholder={t("todos.subtask_placeholder")}
              placeholderTextColor={C.textTertiary}
              returnKeyType="next"
              // Return keeps the keyboard up and starts the line under this one.
              submitBehavior="submit"
              onSubmitEditing={() => addAfter(item.key)}
              maxLength={500}
              accessibilityLabel={t("todos.subtask_placeholder")}
              underlineColorAndroid="transparent"
            />
          ) : (
            <Text style={[s.text, item.checked && s.done]}>{item.content}</Text>
          )}
          {editable ? (
            <Pressable
              hitSlop={Space.xs}
              style={s.remove}
              onPress={() => {
                selection();
                onChange(items.filter((other) => other.key !== item.key));
              }}
              accessibilityRole="button"
              accessibilityLabel={t("todos.subtask_remove")}
            >
              <Icon name="close" size={IconSize.xs} color={C.textTertiary} />
            </Pressable>
          ) : null}
        </View>
      ))}
    </View>
  );
}

/** A line's mark: a checkbox on the to-do's page, a plain circle on a new to-do. */
function SubtaskMark({ item, tickable, editable, onTick }: {
  item: SubtaskDraft;
  tickable: boolean;
  editable: boolean;
  onTick: () => void;
}) {
  const { t } = useTranslation();
  const C = useTheme();
  if (!tickable) {
    // A new to-do's line is not done yet: a plain mark, nothing to tick or to hear.
    return (
      <View accessible={false} importantForAccessibility="no-hide-descendants">
        <Icon name="circle" size={IconSize.sm} color={C.textTertiary} />
      </View>
    );
  }
  return (
    <Pressable
      disabled={!editable}
      hitSlop={Space.xs}
      onPress={() => {
        selection();
        onTick();
      }}
      accessibilityRole="checkbox"
      accessibilityLabel={item.content || t("todos.subtask_placeholder")}
      accessibilityState={{ checked: item.checked, disabled: !editable }}
    >
      <Icon
        name={item.checked ? "check-circle-filled" : "circle"}
        size={IconSize.sm}
        color={item.checked ? C.primary : C.textTertiary}
      />
    </Pressable>
  );
}

function makeStyles(C: Theme) {
  return StyleSheet.create({
    list: { gap: Space.xxs },
    line: { flexDirection: "row", alignItems: "center", gap: Space.sm, minHeight: Space.minTouch },
    text: { ...Type.body, color: C.text, flex: 1, paddingVertical: Space.xxs },
    done: { color: C.textSecondary, textDecorationLine: "line-through" },
    remove: { minWidth: Space.minTouch, minHeight: Space.minTouch, alignItems: "center", justifyContent: "center" },
  });
}
