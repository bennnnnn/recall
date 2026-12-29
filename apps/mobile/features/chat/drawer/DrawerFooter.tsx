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
 * picture and name, which opens the plans page on Free and Settings on Pro; Settings at the
 * right. Only Free wears a badge: it is there to invite the upgrade, so Pro shows none.
 */
export function DrawerFooter({ styles: s, paddingBottom, onPlans, onSettings }: Props) {
  const { t, i18n } = useTranslation();
  const { user, token } = useAuth();
  const name = getDisplayName(user?.name, user?.email || t("common.you"), i18n.language);
  const free = planOf(user) === "free";
  const freeName = t(planNameKey("free"));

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
        accessibilityLabel={free ? `${name}, ${freeName}` : name}
        accessibilityHint={
          free ? t("upgrade.headline", { plan: t(planNameKey("pro")) }) : t("settings.title")
        }
      >
        <Avatar name={user?.name || user?.email || null} uri={user?.avatar_url} token={token} size={32} muted />
        <Text style={s.accountName} numberOfLines={1}>
          {name}
        </Text>
        {free ? (
          <View testID="drawer-plan-badge" style={[s.planBadge, s.planBadgeFree]}>
            <Text style={[s.planBadgeText, s.planBadgeTextFree]} numberOfLines={1}>
              {freeName}
            </Text>
          </View>
        ) : null}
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
