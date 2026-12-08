import { useEffect, useMemo, useRef, useState } from "react";
import { StyleSheet, View, type TextInputInstance } from "react-native";
import { useTranslation } from "react-i18next";

import { useAuth } from "@/contexts/AuthContext";
import { emailSignInOffered } from "@/features/auth/api";
import { onReconnect } from "@/lib/network/reconnectRefresh";
import { AgreeLine } from "@/features/auth/components/AgreeLine";
import { SIGN_IN_GENERIC_KEY, SignInRefusedError } from "@/features/auth/model/signInRefusal";
import { Space } from "@/lib/theme/space";
import { type Theme, useTheme } from "@/lib/theme/colors";
import { Type, Weight } from "@/lib/theme/type";
import { Button } from "@/ui/controls/Button";
import { TextField } from "@/ui/controls/TextField";
import { Sheet } from "@/ui/overlay/Sheet";
import { SheetFormHeader } from "@/ui/overlay/SheetFormHeader";

type Props = {
  visible: boolean;
  onClose: () => void;
};

/** How long the login screen waits to ask again when the API gave no answer. */
export const EMAIL_SIGN_IN_RETRY_MS = 30_000;

/** Whether the server has the store-review sign-in on: asked as the login screen opens, and
 * again after a reconnect or, with no answer, every `EMAIL_SIGN_IN_RETRY_MS`. False until a yes. */
function useEmailSignInOffered(): boolean {
  const [offered, setOffered] = useState(false);
  useEffect(() => {
    let live = true;
    let asking = false;
    let retry: ReturnType<typeof setTimeout> | undefined;
    const ask = () => {
      // One ask at a time: a reconnect during a stalled one adds no second ask or timer.
      if (asking) return;
      asking = true;
      clearTimeout(retry);
      void emailSignInOffered().then((answer) => {
        asking = false;
        if (!live) return;
        if (answer === null) retry = setTimeout(ask, EMAIL_SIGN_IN_RETRY_MS);
        else setOffered(answer);
      });
    };
    ask();
    const stopReconnect = onReconnect(ask);
    return () => {
      live = false;
      clearTimeout(retry);
      stopReconnect();
    };
  }, []);
  return offered;
}

/** The store reviewers' way in on the login screen: a quiet link, not a third button, shown
 * only while the server has the review sign-in on (on for a store review, off after), so no
 * one else sees a form that would refuse them. */
export function EmailSignInLink({ disabled }: { disabled: boolean }) {
  const { t } = useTranslation();
  const offered = useEmailSignInOffered();
  const [open, setOpen] = useState(false);
  if (!offered) return null;
  return (
    <>
      <Button
        title={t("login.email_link")}
        variant="ghost"
        size="sm"
        onPress={() => setOpen(true)}
        disabled={disabled}
        style={s.link}
      />
      <EmailSignInSheet visible={open} onClose={() => setOpen(false)} />
    </>
  );
}

/**
 * Email and password, for the store-review account only (the API's `POST /auth/email`,
 * modules/account/review_login.py): App Review and Play review cannot sign in with a
 * Google or Apple account of ours. The server's refusal shows under the password, as the
 * sign-in buttons word it (`signInRefusal.ts`); a server with the account unset answers
 * 404, read as the generic line. Its Sign in is a sign-in tap like the buttons', so the
 * agreement line they sit over is repeated here, where the keyboard cannot hide it.
 */
export function EmailSignInSheet({ visible, onClose }: Props) {
  const { t } = useTranslation();
  const theme = useTheme();
  const agree = useMemo(() => agreeStyles(theme), [theme]);
  const passwordRef = useRef<TextInputInstance>(null);
  const { signInWithEmail } = useAuth();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const close = () => {
    if (busy) return;
    setPassword("");
    setError(null);
    onClose();
  };

  const submit = async () => {
    if (busy || !email.trim() || !password) return;
    setBusy(true);
    setError(null);
    try {
      // Signed in, the login screen is left for the chat and this sheet goes with it.
      await signInWithEmail(email.trim(), password);
    } catch (refusal) {
      setError(t(refusal instanceof SignInRefusedError ? refusal.key : SIGN_IN_GENERIC_KEY));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Sheet
      visible={visible}
      onClose={close}
      variant="bottom"
      keyboardAvoiding
      withHandle={false}
      contentContainerStyle={s.sheet}
    >
      <SheetFormHeader
        title={t("login.email_title")}
        onCancel={close}
        onSave={() => void submit()}
        cancelLabel={t("common.cancel")}
        saveLabel={t("login.email_submit")}
        saving={busy}
      />
      <View style={s.body}>
        <TextField
          label={t("login.email_label")}
          value={email}
          onChangeText={(text) => {
            setEmail(text);
            setError(null);
          }}
          autoFocus
          autoCapitalize="none"
          autoCorrect={false}
          spellCheck={false}
          autoComplete="email"
          keyboardType="email-address"
          textContentType="username"
          returnKeyType="next"
          submitBehavior="submit"
          onSubmitEditing={() => passwordRef.current?.focus()}
          maxLength={254}
          editable={!busy}
        />
        <TextField
          ref={passwordRef}
          label={t("login.password_label")}
          value={password}
          onChangeText={(text) => {
            setPassword(text);
            setError(null);
          }}
          secureTextEntry
          autoCapitalize="none"
          autoCorrect={false}
          spellCheck={false}
          autoComplete="current-password"
          textContentType="password"
          returnKeyType="go"
          onSubmitEditing={() => void submit()}
          maxLength={1024}
          editable={!busy}
          error={error}
        />
        <AgreeLine style={agree.line} linkStyle={agree.link} />
      </View>
    </Sheet>
  );
}

/** The login screen's agreement line, as it is drawn under the buttons. */
function agreeStyles(theme: Theme) {
  return StyleSheet.create({
    line: { ...Type.caption, ...Weight.regular, color: theme.textSecondary, textAlign: "center" },
    link: { ...Type.caption, ...Weight.medium, color: theme.primary },
  });
}

const s = StyleSheet.create({
  link: { alignSelf: "center" },
  sheet: {
    paddingHorizontal: 0,
    paddingTop: 0,
  },
  body: { padding: Space.md, gap: Space.sm },
});
