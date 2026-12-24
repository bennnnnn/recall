import { useState } from "react";
import { StyleSheet, View } from "react-native";
import { useTranslation } from "react-i18next";

import { FieldSheet } from "@/ui/overlay/FieldSheet";
import { CountryList } from "@/features/account/components/CountryList";
import { SettingsProfile } from "@/features/account/components/SettingsProfile";
import {
  SettingsGroup,
  SettingsLinkRow,
  SettingsPage,
  useSettingsAction,
} from "@/features/account/components/settingsUi";
import { savedCountryLabel } from "@/features/account/model/countries";
import { useAuth } from "@/contexts/AuthContext";
import { Space } from "@/lib/theme/space";
import { NumberWheelDialog } from "@/ui/pickers/NumberWheelDialog";

/** The app's minimum age (its store rating, 13+; the server takes 13 to 120). */
const MIN_AGE = 13;
const MAX_AGE = 120;
/** Where the age wheel opens for someone who never set one. */
const FIRST_AGE = 18;

type Popup = "age" | "country" | "job";

/** Settings → Profile: name and photo, and the facts the assistant uses about you. */
export default function ProfileSettingsScreen() {
  const { user, updateUser } = useAuth();
  const { t, i18n } = useTranslation();
  const action = useSettingsAction();
  const [open, setOpen] = useState<Popup | null>(null);
  const [jobText, setJobText] = useState("");
  const close = () => setOpen(null);

  const saveJob = async () => {
    const job = jobText.trim() || null;
    if (job === (user?.job ?? null) || (await action.run("job", () => updateUser({ job })))) close();
  };

  // These close at the tap; the row shows the save, and a failure is said over the page.
  const saveCountry = (country: string | null) => {
    close();
    if (country !== (user?.country ?? null)) void action.run("country", () => updateUser({ country }));
  };
  const saveAge = (age: number | null) => {
    close();
    if (age !== (user?.age ?? null)) void action.run("age", () => updateUser({ age }));
  };
  /** A row's own save spins on it; another row's holds it, so no change is dropped. */
  const row = (field: Popup) => ({ busy: action.busy === field, disabled: action.busy != null });

  return (
    <>
      <SettingsPage>
        <View style={s.header}>
          <SettingsProfile />
        </View>

        <SettingsGroup label={t("settings.about_you")}>
          <SettingsLinkRow
            title={t("settings.age_label")}
            // Never entered: the store rating's "13+" as the value (owner, 2026-12-06). Nothing
            // is saved for it, so the server reads no age, as before.
            value={
              user?.age != null ? String(user.age) : t("settings.age_min_value", { min: MIN_AGE })
            }
            {...row("age")}
            onPress={() => setOpen("age")}
          />
          <SettingsLinkRow
            title={t("settings.country_label")}
            value={savedCountryLabel(user?.country, i18n.language) || t("settings.not_set")}
            {...row("country")}
            onPress={() => setOpen("country")}
          />
          <SettingsLinkRow
            title={t("settings.job_label")}
            value={user?.job?.trim() || t("settings.not_set")}
            {...row("job")}
            onPress={() => {
              setJobText(user?.job ?? "");
              setOpen("job");
            }}
          />
        </SettingsGroup>
      </SettingsPage>

      <NumberWheelDialog
        visible={open === "age"}
        title={t("settings.your_age")}
        value={user?.age ?? FIRST_AGE}
        min={MIN_AGE}
        max={MAX_AGE}
        none={user?.age != null ? { label: t("settings.not_set"), onConfirm: () => saveAge(null) } : undefined}
        onConfirm={saveAge}
        onCancel={close}
        testID="age-wheel"
      />
      <CountryList
        visible={open === "country"}
        saved={user?.country ?? null}
        onPick={saveCountry}
        onClose={close}
      />
      <FieldSheet
        visible={open === "job"}
        title={t("settings.your_job")}
        value={jobText}
        onChangeText={setJobText}
        onClose={close}
        onSave={() => void saveJob()}
        saving={action.busy === "job"}
        maxLength={128}
        placeholder={t("settings.job_placeholder")}
      />
    </>
  );
}

const s = StyleSheet.create({
  header: { alignItems: "center", paddingTop: Space.md },
});
