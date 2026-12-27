import { View } from "react-native";
import { useTranslation } from "react-i18next";

import { Icon } from "@/ui/icons/Icon";
import { ReminderBadge } from "@/features/chat/components/ReminderBadge";
import { tap } from "@/lib/haptics";
import { ListRow } from "@/ui/list/ListRow";

import type { ConversationListStyles } from "./conversationListStyles";
import { IconSize } from "@/ui/icons/sizes";

type Props = {
  styles: ConversationListStyles;
  showIndicator: boolean;
  unseenCount: number;
  onReminders: () => void;
  onGallery: () => void;
};

/** To-do and Library above the chats, in the chat titles' weight and ink: they read as navigation. */
export function DrawerNavLinks({
  styles: s,
  showIndicator,
  unseenCount,
  onReminders,
  onGallery,
}: Props) {
  const { t } = useTranslation();

  return (
    <View style={s.drawerNav}>
      <ListRow
        appearance="plain"
        leading={
          <View style={s.navIconWrap}>
            <Icon name="calendar" size={IconSize.sm} />
            {showIndicator ? <ReminderBadge count={unseenCount} style={s.navBadge} /> : null}
          </View>
        }
        title={t("drawer.reminders")}
        strong
        accessibilityLabel={
          showIndicator
            ? t("reminders.badge_accessibility", { count: unseenCount })
            : t("drawer.reminders")
        }
        onPress={() => {
          tap();
          onReminders();
        }}
        style={s.navRow}
      />
      <ListRow
        appearance="plain"
        leading={
          <View style={s.navIconWrap}>
            <Icon name="image" size={IconSize.sm} />
          </View>
        }
        title={t("gallery.title")}
        strong
        onPress={() => {
          tap();
          onGallery();
        }}
        style={s.navRow}
      />
    </View>
  );
}
