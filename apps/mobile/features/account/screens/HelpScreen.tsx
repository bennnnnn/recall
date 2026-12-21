import { Text } from "react-native";
import { useTranslation } from "react-i18next";

import {
  SettingsGroup,
  SettingsLinkRow,
  SettingsPage,
  useSettingsAction,
} from "@/features/account/components/settingsUi";
import { openSettingsLink } from "@/features/account/model/openSettingsLink";
import { useActionFeedbackOptional } from "@/contexts/actionFeedbackCore";
import { useAuth } from "@/contexts/AuthContext";
import { appVersion, supportVersionText } from "@/lib/appVersion";
import { planNameKey, planOf } from "@/lib/plan";
import { config } from "@/lib/config";
import { useTheme } from "@/lib/theme/colors";
import { Type } from "@/lib/theme/type";
import { reportRecoverableWarning } from "@/lib/reportRecoverableError";
import { useCopyText } from "@/ui/share/useCopyText";

/**
 * Settings → Help: one way to reach help, Contact support, an email to the configured
 * support address with the app's version, plan and language; a build without one says
 * so instead of opening a share sheet that reaches nobody. With no mail app, the address
 * is copied for any email app instead.
 */
export default function HelpScreen() {
  const { user } = useAuth();
  const { t } = useTranslation();
  const theme = useTheme();
  const action = useSettingsAction();
  const feedback = useActionFeedbackOptional();
  const { copy } = useCopyText();
  const app = appVersion();

  /** What support needs to know, without anything from the user's chats. */
  const reportBody = (title: string) =>
    [
      title,
      "",
      supportVersionText(app, t),
      `${t("settings.plan_label")}: ${t(planNameKey(planOf(user)))}`,
      `${t("settings.language")}: ${user?.locale ?? "en"}`,
    ].join("\n");

  const write = (email: string, titleKey: string) => {
    const title = t(titleKey);
    const subject = `${t("settings.contact_support_subject")}: ${title}`;
    const body = reportBody(title);
    const mailto = `mailto:${email}?subject=${encodeURIComponent(subject)}&body=${encodeURIComponent(body)}`;
    void action.run("mail", async () => {
      if (await openSettingsLink(mailto).then(() => true, () => false)) return;
      if (!(await copy(email))) throw new Error("copy_failed");
      reportRecoverableWarning(feedback, t("settings.mail_copied", { email }));
    }, { errorKey: "settings.link_failed" });
  };

  const supportEmail = config.supportEmail;

  return (
    <SettingsPage>
      {supportEmail ? (
        <SettingsGroup>
          <SettingsLinkRow
            title={t("settings.contact_support")}
            value={supportEmail}
            onPress={() => write(supportEmail, "settings.contact_support")}
          />
        </SettingsGroup>
      ) : (
        <Text style={{ ...Type.secondary, color: theme.textSecondary }}>{t("settings.support_unavailable")}</Text>
      )}
    </SettingsPage>
  );
}
