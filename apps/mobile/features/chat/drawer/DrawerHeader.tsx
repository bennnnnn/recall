import { Pressable, Text, View } from "react-native";
import { useTranslation } from "react-i18next";

import { Icon } from "@/ui/icons/Icon";
import { tap } from "@/lib/haptics";
import { IconSize } from "@/ui/icons/sizes";
import type { Theme } from "@/lib/theme/colors";
import { DYNAMIC_TYPE_MAX } from "@/lib/theme/type";

import type { ConversationListStyles } from "./conversationListStyles";

type Props = {
  styles: ConversationListStyles;
  theme: Theme;
  paddingTop: number;
  onNewChat: () => void;
  selectionMode?: boolean;
  selectedCount?: number;
  onExitSelection?: () => void;
  onSelectAll?: () => void;
};

/**
 * The drawer's top bar: the word "Recall" at the left, New chat at the right (the owner's
 * layout, 2026-12-05). Selecting chats, the bar holds Cancel, the count and Select all.
 */
export function DrawerHeader({
  styles: s,
  theme,
  paddingTop,
  onNewChat,
  selectionMode = false,
  selectedCount = 0,
  onExitSelection,
  onSelectAll,
}: Props) {
  const { t } = useTranslation();

  return (
    <View style={[s.topOverlay, { paddingTop }]} pointerEvents="box-none">
      <View style={s.header}>
        {selectionMode ? (
          <View style={s.selectionHeader}>
            <Pressable
              hitSlop={11}
              onPress={() => {
                tap();
                onExitSelection?.();
              }}
              style={s.selectionHeaderAction}
              accessibilityRole="button"
              accessibilityLabel={t("common.cancel")}
            >
              <Text style={s.selectionHeaderActionText}>{t("common.cancel")}</Text>
            </Pressable>
            <Text style={s.selectionHeaderTitle}>
              {t("drawer.selected_count", { count: selectedCount })}
            </Text>
            <Pressable
              hitSlop={11}
              onPress={() => {
                tap();
                onSelectAll?.();
              }}
              style={s.selectionHeaderAction}
              accessibilityRole="button"
              accessibilityLabel={t("drawer.select_all")}
            >
              <Text style={s.selectionHeaderActionText}>{t("drawer.select_all")}</Text>
            </Pressable>
          </View>
        ) : (
          <View style={s.brandBar}>
            <Text
              style={s.wordmark}
              accessibilityRole="header"
              numberOfLines={1}
              maxFontSizeMultiplier={DYNAMIC_TYPE_MAX}
            >
              {t("app.name")}
            </Text>
            <Pressable
              style={s.newChatBtn}
              hitSlop={6}
              onPress={() => {
                tap();
                onNewChat();
              }}
              accessibilityRole="button"
              accessibilityLabel={t("chat.new_chat")}
            >
              <Icon name="edit" size={IconSize.md} color={theme.onPrimary} />
            </Pressable>
          </View>
        )}
      </View>
    </View>
  );
}
