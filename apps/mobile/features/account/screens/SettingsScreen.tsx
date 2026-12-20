import { useCallback, useMemo, useState } from "react";
import { StyleSheet, View } from "react-native";
import { useFocusEffect, useRouter } from "expo-router";
import { useTranslation } from "react-i18next";

import { AccountSettingsSection } from "@/features/account/components/AccountSettingsSection";
import { ProfileHeader } from "@/features/account/components/ProfileHeader";
import {
  SettingsGroup,
  SettingsLinkRow,
  SettingsMenuRow,
  SettingsPage,
  SettingsSwitchRow,
  useSettingsAction,
} from "@/features/account/components/settingsUi";
import { useAccent, useAppearance, useHaptics } from "@/contexts/AppearanceContext";
import { useAuth } from "@/contexts/AuthContext";
import { useModels } from "@/hooks/useModels";
import { heardVoiceLabel } from "@/features/speech/model/voices";
import { ACCENT_OPTIONS, accentSwatch } from "@/lib/theme/accent";
import { APPEARANCE_OPTIONS } from "@/lib/theme/appearance";
import { LANGUAGES } from "@/lib/i18n/languages";
import { onAppStateChange } from "@/lib/foregroundRefresh";
import { getTtsModel, TTS_DEVICE_MODEL } from "@/features/speech/model/ttsPreference";
import { hasPlanFeature } from "@/lib/plan";
import { permissionLabel, readPermission, type PermissionState } from "@/features/account/model/permissions";
import { Space } from "@/lib/theme/space";
import { useTheme } from "@/lib/theme/colors";

export default function SettingsScreen() {
  const { user, signOut } = useAuth();
  const { t } = useTranslation();
  const router = useRouter();
  const action = useSettingsAction();

  return (
    <SettingsPage ownBarTitle={t("settings.title")}>
      <View style={s.profileHeader}>
        <ProfileHeader
          label={t("settings.profile")}
          onPress={() => router.push("/settings/profile")}
        />
      </View>

      <AccountSettingsSection />

      <AppPreferences />
      <AssistantPreferences />
      <NotificationPreferences />

      <SettingsGroup label={t("settings.data_and_privacy")}>
        <SettingsLinkRow
          icon="shield"
          title={t("settings.data_controls")}
          accessibilityHint={t("settings.data_controls_summary")}
          value={user?.web_search_enabled === false ? t("settings.web_search_off") : undefined}
          href="/settings/data-controls"
        />
        <SettingsLinkRow
          icon="lock"
          title={t("settings.security")}
          accessibilityHint={t("settings.security_summary")}
          href="/settings/security"
        />
      </SettingsGroup>

      <SettingsGroup label={t("settings.support")}>
        <SettingsLinkRow
          icon="help"
          title={t("settings.help")}
          accessibilityHint={t("settings.help_summary")}
          href="/settings/help"
        />
        <SettingsLinkRow
          icon="info"
          title={t("settings.about")}
          accessibilityHint={t("settings.about_summary")}
          href="/settings/about"
        />
      </SettingsGroup>

      <SettingsGroup>
        <SettingsLinkRow
          icon="log-out"
          title={t("settings.sign_out")}
          danger
          busy={action.busy === "sign-out"}
          onPress={() =>
            void action.run(
              "sign-out",
              async () => {
                await signOut();
                router.replace("/login");
              },
              {
                confirm: {
                  title: t("settings.sign_out_confirm_title"),
                  message: t("settings.sign_out_confirm_body"),
                  cancelLabel: t("common.cancel"),
                  confirmLabel: t("settings.sign_out"),
                  destructive: true,
                },
              },
            )
          }
        />
      </SettingsGroup>
    </SettingsPage>
  );
}

const s = StyleSheet.create({
  profileHeader: {
    alignItems: "center",
    paddingBottom: Space.xs,
  },
});

function AppPreferences() {
  const { user, updateUser } = useAuth();
  const { t } = useTranslation();
  const theme = useTheme();
  const { preference, setPreference } = useAppearance();
  const { accent, setAccent } = useAccent();
  const haptics = useHaptics();
  const action = useSettingsAction();
  const appearanceOptions = useMemo(
    () => APPEARANCE_OPTIONS.map((key) => ({ key, label: t(`settings.appearance_${key}`) })),
    [t],
  );
  const accentOptions = useMemo(
    () =>
      ACCENT_OPTIONS.map((key) => ({
        key,
        label: t(`settings.accent_${key}`),
        swatch: accentSwatch(key, theme.scheme),
      })),
    [t, theme.scheme],
  );
  const languageOptions = useMemo(
    () => LANGUAGES.map((lang) => ({ key: lang.code, label: lang.label })),
    [],
  );
  const language = LANGUAGES.find((lang) => lang.code === user?.locale) ?? LANGUAGES[0];

  return (
    <SettingsGroup label={t("settings.experience")}>
      <SettingsMenuRow
        icon="contrast"
        title={t("settings.appearance")}
        accessibilityHint={t("settings.appearance_summary")}
        value={t(`settings.appearance_${preference}`)}
        options={appearanceOptions}
        selectedKey={preference}
        onSelect={(next) => void setPreference(next)}
      />
      <SettingsMenuRow
        icon="palette"
        title={t("settings.accent")}
        accessibilityHint={t("settings.accent_summary")}
        value={t(`settings.accent_${accent}`)}
        options={accentOptions}
        selectedKey={accent}
        onSelect={(next) => void setAccent(next)}
      />
      <SettingsMenuRow
        icon="languages"
        title={t("settings.language")}
        value={language.label}
        options={languageOptions}
        selectedKey={language.code}
        busy={action.busy === "language"}
        onSelect={(code) => void action.run("language", () => updateUser({ locale: code }))}
      />
      <SettingsSwitchRow
        icon="vibrate"
        title={t("settings.haptics")}
        value={haptics.enabled}
        onValueChange={(next) => void haptics.setEnabled(next)}
      />
    </SettingsGroup>
  );
}

function AssistantPreferences() {
  const { t } = useTranslation();
  const { user } = useAuth();
  const { autoEnabled, modelEnabledSet, models, isPaid } = useModels();
  const [deviceVoice, setDeviceVoice] = useState<boolean | null>(null);
  useFocusEffect(useCallback(() => {
    let active = true;
    void getTtsModel().then((source) => {
      if (active) setDeviceVoice(source === TTS_DEVICE_MODEL);
    });
    return () => { active = false; };
  }, []));
  const activeModels = models.filter((model) =>
    modelEnabledSet.has(model.id) && model.available && (isPaid || model.plan_access === "free"),
  );
  const modelsValue = autoEnabled
    ? t("settings.model_auto")
    : t("settings.models_enabled", { count: activeModels.length });
  const voiceValue = deviceVoice == null ? undefined
    : deviceVoice || !hasPlanFeature(user, "speech_tts")
      ? t("settings.voice_on_device") : heardVoiceLabel(user) ?? undefined;
  return (
    <SettingsGroup label={t("settings.assistant")}>
      <SettingsLinkRow
        icon="user-circle"
        title={t("settings.personalization")}
        accessibilityHint={t("settings.personalization_summary")}
        href="/settings/preferences"
      />
      <SettingsLinkRow
        icon="box"
        title={t("settings.memory")}
        accessibilityHint={t("settings.memory_desc")}
        value={user?.memory_enabled !== false ? t("settings.on") : t("settings.off")}
        href="/settings/memory-settings"
      />
      <SettingsLinkRow
        icon="sparkles"
        title={t("settings.model")}
        accessibilityHint={t("settings.model_summary")}
        value={modelsValue}
        href="/settings/models"
      />
      <SettingsLinkRow
        icon="volume"
        title={t("settings.voice")}
        accessibilityHint={t("settings.voice_summary")}
        value={voiceValue}
        href="/settings/voice"
      />
    </SettingsGroup>
  );
}

function NotificationPreferences() {
  const { user } = useAuth();
  const { t } = useTranslation();
  const [permission, setPermission] = useState<PermissionState | null>(null);
  useFocusEffect(useCallback(() => {
    let version = 0;
    const refresh = () => {
      const request = ++version;
      void readPermission("notifications").then((value) => {
        if (request === version) setPermission(value);
      });
    };
    refresh();
    const unsubscribe = onAppStateChange((_, returned) => { if (returned) refresh(); });
    return () => { version++; unsubscribe(); };
  }, []));
  const notificationsValue = permission === "granted"
    ? t(user?.push_notifications_enabled === false ? "settings.off" : "settings.on")
    : permission && permissionLabel(permission, t);
  return (
    <SettingsGroup>
      <SettingsLinkRow
        icon="bell"
        title={t("settings.notifications")}
        accessibilityHint={t("settings.notifications_summary")}
        value={notificationsValue ?? undefined}
        href="/settings/notifications"
      />
      <SettingsLinkRow
        icon="shield"
        title={t("settings.permissions")}
        href="/settings/permissions"
      />
    </SettingsGroup>
  );
}
