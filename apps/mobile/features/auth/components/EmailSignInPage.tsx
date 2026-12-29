import { useMemo, useRef, useState } from "react";
import { Platform, StyleSheet, Text, View, type TextInputInstance } from "react-native";
import { useTranslation } from "react-i18next";

import { AgreeLine } from "@/features/auth/components/AgreeLine";
import { AuthScrollLayout } from "@/features/auth/components/AuthScrollLayout";
import { type EmailStep, useEmailSignIn } from "@/features/auth/hooks/useEmailSignIn";
import { CODE_LENGTH, type CodeSelection, enteredCode } from "@/features/auth/model/codeEntry";
import { useReduceMotion } from "@/lib/theme/motion";
import { Space } from "@/lib/theme/space";
import { type Theme, useTheme } from "@/lib/theme/colors";
import { Type, Weight } from "@/lib/theme/type";
import { Button } from "@/ui/controls/Button";
import { HeaderButton } from "@/ui/controls/HeaderButton";
import { SegmentedControl } from "@/ui/controls/SegmentedControl";
import { TextField } from "@/ui/controls/TextField";
import { useKeyboardHeight } from "@/ui/hooks/useKeyboardHeight";
import { FullScreenModal } from "@/ui/overlay/FullScreenModal";

type Props = {
  visible: boolean;
  onClose: () => void;
};

type Flow = ReturnType<typeof useEmailSignIn>;

const TITLE_KEYS: Record<EmailStep, string> = {
  signup: "login.sign_up",
  signin: "login.email_submit",
  forgot: "login.new_password",
  reset: "login.new_password",
};
const SUBMIT_KEYS: Record<EmailStep, string> = {
  signup: "login.sign_up",
  signin: "login.email_submit",
  forgot: "login.send_code",
  reset: "login.reset_submit",
};

/** The login screen's way in by email, under the sign-in buttons. */
export function EmailSignInLink({ disabled }: { disabled: boolean }) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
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
      <EmailSignInPage visible={open} onClose={() => setOpen(false)} />
    </>
  );
}

/**
 * Create an account or sign in, with an email and a password: the choice is at the top, and
 * the title and the button say which (owner, 2026-12-29). A code is asked only for a forgotten
 * password. A refusal shows under the field it is about. The button is a sign-in tap like the
 * login screen's, so the agreement line they sit over is repeated here, where the keyboard
 * cannot hide it.
 */
export function EmailSignInPage({ visible, onClose }: Props) {
  const { t } = useTranslation();
  const theme = useTheme();
  const themed = useMemo(() => makeStyles(theme), [theme]);
  const reduceMotion = useReduceMotion();
  const flow = useEmailSignIn(onClose);
  const { step, busy } = flow;
  const keyboardHeight = useKeyboardHeight(visible);
  // The layout lifts itself over the keyboard on iOS; Android resizes nothing (edge to edge).
  const lift = Platform.OS === "android" ? keyboardHeight : 0;

  return (
    <FullScreenModal visible={visible} onRequestClose={flow.back} animationType={reduceMotion ? "none" : "slide"}>
      <View style={[themed.page, { paddingBottom: lift }]} testID="email-sign-in-page">
        <AuthScrollLayout
          keyboardOpen={keyboardHeight > 0}
          footer={<AgreeLine style={themed.line} linkStyle={themed.link} />}
        >
          <HeaderButton
            icon="arrow-left"
            variant="plain"
            onPress={flow.back}
            disabled={busy}
            accessibilityLabel={t("common.back")}
            style={s.back}
          />
          <View style={s.form}>
            <Text style={themed.title} accessibilityRole="header">{t(TITLE_KEYS[step])}</Text>
            {step === "signup" || step === "signin" ? (
              <SegmentedControl
                segments={[
                  { key: "signup", label: t("login.sign_up") },
                  { key: "signin", label: t("login.email_submit") },
                ]}
                value={step}
                onChange={flow.goTo}
                accessibilityLabel={t("login.email_link")}
                testID="email-choice"
              />
            ) : null}
            <Fields flow={flow} />
            <Button title={t(SUBMIT_KEYS[step])} size="lg" onPress={flow.submit} loading={busy} disabled={busy} testID="email-submit" />
            {step === "signin" ? (
              <Button
                title={t("login.forgot_password")}
                variant="ghost"
                size="sm"
                onPress={() => flow.goTo("forgot")}
                disabled={busy}
                style={s.link}
              />
            ) : null}
            {step === "reset" ? (
              <Button
                title={t("login.code_resend")}
                variant="ghost"
                size="sm"
                onPress={flow.resend}
                disabled={busy || !flow.resendReady}
                style={s.link}
              />
            ) : null}
          </View>
          {/* As tall as the back arrow's row: the form sits in the middle of the page. */}
          <View style={s.balance} />
        </AuthScrollLayout>
      </View>
    </FullScreenModal>
  );
}

/** The step's fields. They stay editable while the server answers: disabled, Android drops
 * their focus and keyboard (review of #3199); keys then change nothing. */
function Fields({ flow }: { flow: Flow }) {
  const { step, values, busy, submit } = flow;
  const { t } = useTranslation();
  const password = useRef<TextInputInstance>(null);
  const errorOn = (field: "email" | "password") => (flow.error?.field === field ? flow.error.text : null);
  const choosing = step !== "signin";
  return (
    <>
      {step === "reset" ? <CodeField flow={flow} onDone={() => password.current?.focus()} /> : (
        <TextField
          label={t("login.email_label")}
          helper={step === "forgot" ? t("login.forgot_help") : undefined}
          value={values.email}
          onChangeText={(text) => {
            if (!busy) flow.change("email", text);
          }}
          autoFocus
          autoCapitalize="none"
          autoCorrect={false}
          spellCheck={false}
          autoComplete="email"
          keyboardType="email-address"
          textContentType="username"
          returnKeyType={step === "forgot" ? "go" : "next"}
          submitBehavior="submit"
          onSubmitEditing={() => {
            if (step === "forgot") submit();
            else password.current?.focus();
          }}
          maxLength={254}
          error={errorOn("email")}
        />
      )}
      {step === "forgot" ? null : (
        <TextField
          // iOS keeps a mounted field's kind: signing in was offered a new "strong password".
          key={choosing ? "new" : "current"}
          ref={password}
          label={t(step === "reset" ? "login.new_password" : "login.password_label")}
          helper={choosing ? t("login.password_help") : undefined}
          value={values.password}
          onChangeText={(text) => {
            if (!busy) flow.change("password", text);
          }}
          secureTextEntry
          autoCapitalize="none"
          autoCorrect={false}
          spellCheck={false}
          autoComplete={choosing ? "new-password" : "current-password"}
          textContentType={choosing ? "newPassword" : "password"}
          returnKeyType="go"
          submitBehavior="submit"
          onSubmitEditing={submit}
          maxLength={1024}
          error={errorOn("password")}
        />
      )}
    </>
  );
}

/** The emailed code; at its sixth digit the new password is next. */
function CodeField({ flow, onDone }: { flow: Flow; onDone: () => void }) {
  const { t } = useTranslation();
  const { code } = flow.values;
  // The field's cursor before a change: a code pasted beside typed digits is the code.
  const selection = useRef<CodeSelection>({ start: 0, end: 0 });
  return (
    <TextField
      label={t("login.code_label")}
      helper={flow.note ?? undefined}
      value={code}
      onSelectionChange={(event) => { selection.current = event.nativeEvent.selection; }}
      onChangeText={(text) => {
        if (flow.busy) return;
        const digits = enteredCode(code, text, selection.current);
        if (digits === code) return;
        flow.change("code", digits);
        if (digits.length === CODE_LENGTH) onDone();
      }}
      autoFocus
      keyboardType="number-pad"
      autoComplete="one-time-code"
      textContentType="oneTimeCode"
      // No maxLength: it cut a pasted " 042 817" to "042 8" before the spaces were dropped.
      error={flow.error?.field === "code" ? flow.error.text : null}
    />
  );
}

function makeStyles(theme: Theme) {
  return StyleSheet.create({
    page: { flex: 1, backgroundColor: theme.bg },
    title: { ...Type.display, color: theme.text },
    // The login screen's agreement line, as it is drawn under the buttons.
    line: { ...Type.caption, ...Weight.regular, color: theme.textSecondary, textAlign: "center" },
    link: { ...Type.caption, ...Weight.medium, color: theme.primary },
  });
}

const s = StyleSheet.create({
  link: { alignSelf: "center" },
  form: { flexGrow: 1, justifyContent: "center", gap: Space.md },
  back: { alignSelf: "flex-start", marginLeft: -Space.sm },
  balance: { height: Space.minTouch, flexShrink: 1 },
});
