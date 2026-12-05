import { Pressable, Text, View } from "react-native";
import { useTranslation } from "react-i18next";

import { Avatar } from "@/components/Avatar";
import { useAuth } from "@/contexts/AuthContext";
import { tap } from "@/lib/haptics";
import { planNameKey, planOf } from "@/lib/plan";
import { getDisplayName } from "@/lib/profile";
import { HeaderButton } from "@/ui/controls/HeaderButton";

import type { ConversationListStyles } from "./conversationListStyles";

type Props = {
  styles: ConversationListStyles;
  paddingBottom: number;
  /** Free: the plans page. */
  onPlans: () => void;
  onSettings: () => void;
};

/**
 * The drawer's bottom bar (the owner's layout, 2026-12-05): the account at the left, its
 * picture, name and plan, which opens the plans page on Free and Settings on Pro; Settings
 * at the right.
 */
export function DrawerFooter({ styles: s, paddingBottom, onPlans, onSettings }: Props) {
  const { t, i18n } = useTranslation();
  const { user, token } = useAuth();
  const name = getDisplayName(user?.name, t("common.you"), i18n.language);
  const plan = planOf(user);
  const planName = t(planNameKey(plan));
  const free = plan === "free";

  return (
    <View testID="drawer-footer" style={[s.footer, s.chromeBar, { paddingBottom }]}>
      <Pressable
        style={s.accountRow}
        onPress={() => {
          tap();
          if (free) onPlans();
          else onSettings();
        }}
        accessibilityRole="button"
        accessibilityLabel={`${name}, ${planName}`}
        accessibilityHint={
          free ? t("upgrade.headline", { plan: t(planNameKey("pro")) }) : t("settings.title")
        }
      >
        <Avatar name={user?.name ?? null} uri={user?.avatar_url} token={token} size={32} />
        <Text style={s.accountName} numberOfLines={1}>
          {name}
        </Text>
        <View testID="drawer-plan-badge" style={[s.planBadge, free ? s.planBadgeFree : s.planBadgePro]}>
          <Text style={[s.planBadgeText, free ? s.planBadgeTextFree : s.planBadgeTextPro]} numberOfLines={1}>
            {planName}
          </Text>
        </View>
      </Pressable>
      <HeaderButton
        variant="plain"
        icon="settings"
        onPress={() => {
          tap();
          onSettings();
        }}
        accessibilityLabel={t("settings.title")}
      />
    </View>
  );
}
