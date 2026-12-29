import { Platform, Text } from "react-native";
import { useTranslation } from "react-i18next";

import { SettingsGroup, SettingsLinkRow, SettingsPage } from "@/features/account/components/settingsUi";
import { useAuth } from "@/contexts/AuthContext";
import { lastFailedCall } from "@/lib/api/failedCall";
import { appVersion, supportVersionText } from "@/lib/appVersion";
import { planNameKey, planOf } from "@/lib/plan";
import { config } from "@/lib/config";
import { openAllowedUrl } from "@/lib/links/schemePolicy";
import { useTheme } from "@/lib/theme/colors";
import { Type } from "@/lib/theme/type";

/** The phone's system, and on Android its model: never the name its owner gave it. */
function phoneText(): string {
  if (Platform.OS !== "android") return `iOS ${Platform.Version}`;
  const { Release, Model } = Platform.constants;
  return `Android ${Release} (${Model})`;
}

/**
 * Settings → Help: one way to reach help, Contact support. A tap opens an email to the
 * configured support address with room to write, then what support needs to find the problem:
 * the app's version, the phone, the plan and language, and a reference (the account's id and
 * the last call the API failed, the ids its log lines carry); nothing from the user's chats.
 * The row does not show the address (owner, 2026-12-29). A build without one says so. A tap
 * says nothing where the phone has no mail app (owner, 2026-12-26).
 */
export default function HelpScreen() {
  const { user } = useAuth();
  const { t } = useTranslation();
  const theme = useTheme();

  const write = (email: string) => {
    const reference = [user?.id, lastFailedCall()].filter(Boolean).join(" ");
    const body = [
      "",
      "",
      "",
      supportVersionText(appVersion(), t),
      phoneText(),
      `${t("settings.plan_label")}: ${t(planNameKey(planOf(user)))}`,
      `${t("settings.language")}: ${user?.locale ?? "en"}`,
      ...(reference ? [`${t("settings.support_reference")}: ${reference}`] : []),
    ].join("\r\n");
    const subject = encodeURIComponent(t("settings.contact_support_subject"));
    void openAllowedUrl(`mailto:${email}?subject=${subject}&body=${encodeURIComponent(body)}`);
  };

  const supportEmail = config.supportEmail;

  return (
    <SettingsPage>
      {supportEmail ? (
        <SettingsGroup>
          <SettingsLinkRow
            title={t("settings.contact_support")}
            onPress={() => write(supportEmail)}
          />
        </SettingsGroup>
      ) : (
        <Text style={{ ...Type.secondary, color: theme.textSecondary }}>{t("settings.support_unavailable")}</Text>
      )}
    </SettingsPage>
  );
}
