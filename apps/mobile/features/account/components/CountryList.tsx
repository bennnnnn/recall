import { useMemo, useState } from "react";
import { FlatList, StyleSheet, Text, View } from "react-native";
import { useTranslation } from "react-i18next";

import {
  countryByCode,
  savedCountryCode,
  savedCountryName,
  searchCountries,
} from "@/features/account/model/countries";
import { selection } from "@/lib/haptics";
import { deviceRegion } from "@/lib/i18n/deviceLanguage";
import { type Theme, useTheme } from "@/lib/theme/colors";
import { Space } from "@/lib/theme/space";
import { Type } from "@/lib/theme/type";
import { IconButton } from "@/ui/controls/IconButton";
import { SearchField } from "@/ui/controls/SearchField";
import { useKeyboardHeight } from "@/ui/hooks/useKeyboardHeight";
import { useWindowInsets } from "@/ui/hooks/useWindowInsets";
import { ListRow } from "@/ui/list/ListRow";
import { FullScreenModal } from "@/ui/overlay/FullScreenModal";

type Props = {
  /** The country the account holds. */
  saved: string | null;
  /** The name to save; null for "Not set". */
  onPick: (country: string | null) => void;
  onClose: () => void;
};

type Item = { key: string; code: string | null; name: string };

/** Every country to scroll or search, the phone's own first. A tap picks one and closes. */
export function CountryList({ visible, ...props }: Props & { visible: boolean }) {
  return (
    <FullScreenModal visible={visible} onRequestClose={props.onClose}>
      <CountryPage {...props} />
    </FullScreenModal>
  );
}

/** Mounted with each opening, so a search never outlives it. */
function CountryPage({ saved, onPick, onClose }: Props) {
  const { t, i18n } = useTranslation();
  const theme = useTheme();
  const s = useMemo(() => makeStyles(theme), [theme]);
  const insets = useWindowInsets();
  const keyboard = useKeyboardHeight();
  const [query, setQuery] = useState("");
  const language = i18n.language;
  const current = savedCountryCode(saved, language);

  const items = useMemo<Item[]>(() => {
    const found = searchCountries(query, language).map((country) => ({ ...country, key: country.code }));
    if (query.trim()) return found;
    const own = countryByCode(deviceRegion(), language);
    return [
      ...(saved?.trim() ? [{ key: "none", code: null, name: t("settings.not_set") }] : []),
      ...(own ? [{ ...own, key: "phone" }] : []),
      ...found,
    ];
  }, [query, language, saved, t]);

  const pick = (code: string | null) => {
    selection();
    onPick(code ? savedCountryName(code) : null);
  };

  return (
    <View style={[s.page, { paddingTop: insets.top }]}>
      <View style={s.header}>
        <IconButton
          name="close"
          onPress={onClose}
          accessibilityLabel={t("common.close")}
          testID="country-list-close"
        />
        <Text style={s.title} numberOfLines={1} accessibilityRole="header">
          {t("settings.your_country")}
        </Text>
        <View style={s.headerEnd} />
      </View>
      <SearchField
        value={query}
        onChangeText={setQuery}
        placeholder={t("settings.country_search")}
        onClear={() => setQuery("")}
        clearAccessibilityLabel={t("gallery.search_clear_a11y")}
        style={s.search}
      />
      <FlatList
        data={items}
        keyExtractor={(item) => item.key}
        keyboardShouldPersistTaps="handled"
        keyboardDismissMode="on-drag"
        initialNumToRender={20}
        contentContainerStyle={{ paddingHorizontal: Space.md, paddingBottom: Math.max(keyboard, insets.bottom) + Space.md }}
        ListEmptyComponent={<Text style={s.empty}>{t("gallery.empty_search")}</Text>}
        renderItem={({ item }) => (
          <ListRow
            appearance="plain"
            title={item.name}
            accessory={item.code && item.code === current ? "check" : undefined}
            onPress={() => pick(item.code)}
            testID={`country-${item.key}`}
          />
        )}
      />
    </View>
  );
}

function makeStyles(theme: Theme) {
  return StyleSheet.create({
    page: { flex: 1, backgroundColor: theme.bg },
    header: { flexDirection: "row", alignItems: "center", paddingHorizontal: Space.xs },
    headerEnd: { width: Space.minTouch },
    title: { flex: 1, ...Type.navTitle, color: theme.text, textAlign: "center" },
    search: { marginHorizontal: Space.md, marginVertical: Space.sm },
    empty: { ...Type.secondary, color: theme.textSecondary, textAlign: "center", padding: Space.lg },
  });
}
