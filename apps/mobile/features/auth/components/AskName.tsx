import { useEffect, useMemo, useState } from "react";
import { Platform, StyleSheet, Text, View } from "react-native";
import { usePathname } from "expo-router";
import { useTranslation } from "react-i18next";

import { useAuth, useAuthOptional } from "@/contexts/AuthContext";
import { AuthScrollLayout } from "@/features/auth/components/AuthScrollLayout";
import { markNameAsked, useNameDue } from "@/features/auth/model/nameAsk";
import { sanitizeDisplayName } from "@/lib/profile";
import { reportFailure } from "@/lib/sentry";
import { type Theme, useTheme } from "@/lib/theme/colors";
import { useReduceMotion } from "@/lib/theme/motion";
import { Space } from "@/lib/theme/space";
import { Type } from "@/lib/theme/type";
import { Button } from "@/ui/controls/Button";
import { TextField } from "@/ui/controls/TextField";
import { useKeyboardHeight } from "@/ui/hooks/useKeyboardHeight";
import { FullScreenModal } from "@/ui/overlay/FullScreenModal";
import { useCountFullScreenOpen, useCountWelcomePage } from "@/ui/overlay/fullScreenOpen";

/** The email page slides away first: iOS never shows a modal opened while another closes. */
const OPEN_AFTER_MS = 600;

/**
 * Mounted once in the root layout: after signing up with an email, "What's your name?" on a page
 * of its own, which can be skipped (owner, 2026-12-29). The first tour, the plans and the phone's
 * notification prompt wait for it.
 */
export function AskName() {
  const due = useNameDue();
  const onHome = usePathname() === "/";
  const [openFor, setOpenFor] = useState<string | null>(null);
  const [visible, setVisible] = useState(false);
  // Signed out under it (a save the server refused), the page goes with its account.
  const id = useAuthOptional()?.user?.id;
  const shown = visible && id === openFor;
  const ready = onHome && due !== openFor ? due : null;
  useCountFullScreenOpen(ready !== null);
  useCountWelcomePage(ready !== null || shown);
  useEffect(() => {
    if (!ready) return;
    const timer = setTimeout(() => {
      setOpenFor(ready);
      setVisible(true);
    }, OPEN_AFTER_MS);
    return () => clearTimeout(timer);
  }, [ready]);
  if (!openFor) return null;
  const close = () => {
    setVisible(false);
    void markNameAsked(openFor);
  };
  return <NamePage key={openFor} visible={shown} onClose={close} />;
}

function NamePage({ visible, onClose }: { visible: boolean; onClose: () => void }) {
  const { t } = useTranslation();
  const theme = useTheme();
  const themed = useMemo(() => makeStyles(theme), [theme]);
  const reduceMotion = useReduceMotion();
  const { updateUser } = useAuth();
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const keyboardHeight = useKeyboardHeight(visible);
  // As on the email page: Android resizes nothing for its keyboard.
  const lift = Platform.OS === "android" ? keyboardHeight : 0;
  const skip = () => {
    if (!busy) onClose();
  };
  const save = async () => {
    if (busy) return;
    const name = sanitizeDisplayName(text);
    if (!name) {
      setError(t("settings.name_invalid"));
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await updateUser({ name });
      onClose();
    } catch (error) {
      reportFailure("ask_name", error);
      setError(t("settings.profile_save_failed"));
    } finally {
      setBusy(false);
    }
  };
  return (
    <FullScreenModal visible={visible} onRequestClose={skip} animationType={reduceMotion ? "none" : "slide"}>
      <View style={[themed.page, { paddingBottom: lift }]} testID="ask-name-page">
        <AuthScrollLayout keyboardOpen={keyboardHeight > 0}>
          <View style={s.form}>
            <Text style={themed.title} accessibilityRole="header">{t("login.name_title")}</Text>
            <TextField
              label={t("settings.name_label")}
              value={text}
              onChangeText={(next) => {
                if (busy) return;
                setText(next);
                setError(null);
              }}
              autoFocus
              autoCapitalize="words"
              autoCorrect={false}
              spellCheck={false}
              autoComplete="name"
              textContentType="name"
              returnKeyType="done"
              submitBehavior="submit"
              onSubmitEditing={() => void save()}
              maxLength={80}
              error={error}
            />
            <Button title={t("common.next")} size="lg" onPress={() => void save()} loading={busy} disabled={busy} />
            <Button title={t("common.skip")} variant="ghost" size="sm" onPress={skip} disabled={busy} style={s.link} />
          </View>
        </AuthScrollLayout>
      </View>
    </FullScreenModal>
  );
}

function makeStyles(theme: Theme) {
  return StyleSheet.create({
    page: { flex: 1, backgroundColor: theme.bg },
    title: { ...Type.display, color: theme.text },
  });
}

const s = StyleSheet.create({
  form: { flexGrow: 1, justifyContent: "center", gap: Space.md },
  link: { alignSelf: "center" },
});
