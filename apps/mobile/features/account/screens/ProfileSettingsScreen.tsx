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
import { type User } from "@/lib/api";
import { Space } from "@/lib/theme/space";
import { alertDialog } from "@/ui/overlay/dialogs";

type AboutField = "age" | "job";

/** The app's minimum age (its store rating, 13+; the server takes 13 to 120). */
const MIN_AGE = 13;

const FIELD_COPY: Record<AboutField, { title: string; placeholder: string; maxLength: number }> = {
  age: { title: "settings.your_age", placeholder: "settings.age_placeholder", maxLength: 3 },
  job: { title: "settings.your_job", placeholder: "settings.job_placeholder", maxLength: 128 },
};

function fieldSeed(user: User, field: AboutField): string {
  if (field === "age") return user.age != null ? String(user.age) : "";
  return user.job ?? "";
}

/** The change to save, `{}` when nothing changed, or null when the age is invalid. */
function fieldPatch(user: User, field: AboutField, text: string): Partial<User> | null {
  const trimmed = text.trim();
  if (field === "age") {
    if (!trimmed) return user.age == null ? {} : { age: null };
    const age = Number.parseInt(trimmed, 10);
    if (!Number.isFinite(age) || age < MIN_AGE || age > 120) return null;
    return age === user.age ? {} : { age };
  }
  const next = trimmed || null;
  return next === (user.job ?? null) ? {} : { job: next };
}

/** Settings → Profile: name and photo, and the facts the assistant uses about you. */
export default function ProfileSettingsScreen() {
  const { user, updateUser } = useAuth();
  const { t, i18n } = useTranslation();
  const action = useSettingsAction();
  const [editField, setEditField] = useState<AboutField | null>(null);
  const [fieldText, setFieldText] = useState("");
  const [countriesOpen, setCountriesOpen] = useState(false);

  const openField = (field: AboutField) => {
    if (!user) return;
    setFieldText(fieldSeed(user, field));
    setEditField(field);
  };

  const saveField = async () => {
    if (!user || !editField) return;
    const patch = fieldPatch(user, editField, fieldText);
    if (patch === null) {
      void alertDialog({ title: t("settings.age_invalid") });
      return;
    }
    if (Object.keys(patch).length === 0) {
      setEditField(null);
      return;
    }
    if (await action.run("field", () => updateUser(patch))) setEditField(null);
  };

  // The list closes at the tap; the row shows the save, and a failure is said over the page.
  const saveCountry = (country: string | null) => {
    setCountriesOpen(false);
    if (country !== (user?.country ?? null)) void action.run("country", () => updateUser({ country }));
  };

  const copy = FIELD_COPY[editField ?? "age"];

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
            // Held while a save runs: a second one started then would be dropped.
            disabled={action.busy != null}
            onPress={() => openField("age")}
          />
          <SettingsLinkRow
            title={t("settings.country_label")}
            value={savedCountryLabel(user?.country, i18n.language) || t("settings.not_set")}
            busy={action.busy === "country"}
            disabled={action.busy != null}
            onPress={() => setCountriesOpen(true)}
          />
          <SettingsLinkRow
            title={t("settings.job_label")}
            value={user?.job?.trim() || t("settings.not_set")}
            disabled={action.busy != null}
            onPress={() => openField("job")}
          />
        </SettingsGroup>
      </SettingsPage>

      <FieldSheet
        visible={editField != null}
        title={t(copy.title)}
        value={fieldText}
        onChangeText={setFieldText}
        onClose={() => setEditField(null)}
        onSave={() => void saveField()}
        saving={action.busy === "field"}
        maxLength={copy.maxLength}
        placeholder={t(copy.placeholder)}
        keyboardType={editField === "age" ? "number-pad" : "default"}
      />
      <CountryList
        visible={countriesOpen}
        saved={user?.country ?? null}
        onPick={saveCountry}
        onClose={() => setCountriesOpen(false)}
      />
    </>
  );
}

const s = StyleSheet.create({
  header: { alignItems: "center", paddingTop: Space.md },
});
