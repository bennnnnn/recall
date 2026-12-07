import { useState } from "react";
import { StyleSheet, View } from "react-native";
import { useTranslation } from "react-i18next";

import { useAuth } from "@/contexts/AuthContext";
import { SIGN_IN_GENERIC_KEY, SignInRefusedError } from "@/features/auth/model/signInRefusal";
import { Space } from "@/lib/theme/space";
import { TextField } from "@/ui/controls/TextField";
import { Sheet } from "@/ui/overlay/Sheet";
import { SheetFormHeader } from "@/ui/overlay/SheetFormHeader";

type Props = {
  visible: boolean;
  onClose: () => void;
};

/**
 * Email and password, for the store-review account only (the API's `POST /auth/email`,
 * modules/account/review_login.py): App Review and Play review cannot sign in with a
 * Google or Apple account of ours. The server's refusal shows under the password, as the
 * sign-in buttons word it (`signInRefusal.ts`); a server with the account unset answers
 * 404, read as the generic line.
 */
export function EmailSignInSheet({ visible, onClose }: Props) {
  const { t } = useTranslation();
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
          onChangeText={setEmail}
          autoFocus
          autoCapitalize="none"
          autoCorrect={false}
          autoComplete="email"
          keyboardType="email-address"
          textContentType="username"
          returnKeyType="next"
          maxLength={254}
          editable={!busy}
        />
        <TextField
          label={t("login.password_label")}
          value={password}
          onChangeText={(text) => {
            setPassword(text);
            setError(null);
          }}
          secureTextEntry
          autoCapitalize="none"
          autoCorrect={false}
          autoComplete="current-password"
          textContentType="password"
          returnKeyType="go"
          onSubmitEditing={() => void submit()}
          maxLength={1024}
          editable={!busy}
          error={error}
        />
      </View>
    </Sheet>
  );
}

const s = StyleSheet.create({
  sheet: {
    paddingHorizontal: 0,
    paddingTop: 0,
  },
  body: { padding: Space.md, gap: Space.sm },
});
