import { useEffect, useMemo, useRef, useState } from "react";
import { Platform, StyleSheet, Text, View } from "react-native";
import { useTranslation } from "react-i18next";

import { useAuth } from "@/contexts/AuthContext";
import { startEmailSignIn } from "@/features/auth/api";
import { AgreeLine } from "@/features/auth/components/AgreeLine";
import { AuthScrollLayout } from "@/features/auth/components/AuthScrollLayout";
import { CODE_LENGTH, type CodeSelection, enteredCode } from "@/features/auth/model/codeEntry";
import { SIGN_IN_GENERIC_KEY, SignInRefusedError } from "@/features/auth/model/signInRefusal";
import { Space } from "@/lib/theme/space";
import { type Theme, useTheme } from "@/lib/theme/colors";
import { Type, Weight } from "@/lib/theme/type";
import { Button } from "@/ui/controls/Button";
import { HeaderButton } from "@/ui/controls/HeaderButton";
import { TextField } from "@/ui/controls/TextField";
import { useKeyboardHeight } from "@/ui/hooks/useKeyboardHeight";
import { FullScreenModal } from "@/ui/overlay/FullScreenModal";

type Props = {
  visible: boolean;
  onClose: () => void;
};

/** Something before an @ and a dotted domain after it: the server's own check
 * (`EmailCodeStartRequest`), so a typo is named here, not refused as a failed sign-in. */
const EMAIL_SHAPE = /^[^@\s]+@[^@\s.]+(\.[^@\s.]+)+$/;
// A code these answers end is no use typed again: the field clears for the next one.
const CODE_SPENT = new Set(["login.error_code_wrong", "login.error_code_expired"]);

type Step = "email" | "code" | "password";

/** The line over the code field: a code sent now, sent again, or none sent because the last
 * still works (review of #3199: it said a new code was sent when none was). */
function codeNoteKey(again: boolean, sent: boolean): string {
  if (!sent) return "login.code_last_works";
  return again ? "login.code_resent" : "login.code_sent";
}

/** The login screen's way in by email, under the sign-in buttons: for an account made with
 * Google or Apple on a phone without that sign-in (an Apple account on Android, a new phone). */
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

/** The server sends an address one code a minute: "Send a new code" waits out the minute after a
 * code was sent, where a press would only be told to wait (review of #3199). */
const RESEND_WAIT_MS = 60_000;

/** Whether a new code may be asked for, and `sent()` to note a code just sent. */
function useResendWait(email: string): [boolean, () => void] {
  const address = email.trim().toLowerCase();
  const [until, setUntil] = useState(() => new Map<string, number>());
  const expires = until.get(address) ?? 0;
  useEffect(() => {
    if (!expires) return;
    const timer = setTimeout(() => setUntil((current) => {
      if (current.get(address) !== expires) return current;
      const next = new Map(current);
      next.delete(address);
      return next;
    }), Math.max(0, expires - Date.now()));
    return () => clearTimeout(timer);
  }, [address, expires]);
  const sent = () => {
    const now = Date.now();
    setUntil((current) => new Map([...current].filter(([, end]) => end > now)).set(address, now + RESEND_WAIT_MS));
  };
  return [!expires, sent];
}

/** Email sign-in's steps: the email, then the code the server emailed or the review password. */
function useEmailSignIn(onClose: () => void) {
  const { t } = useTranslation();
  const { signInWithEmail } = useAuth();
  const [step, setStep] = useState<Step>("email");
  const [email, setEmail] = useState("");
  const [secret, setSecret] = useState("");
  const [note, setNote] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [resendReady, codeSent] = useResendWait(email);

  /** Back from the code or password is the email, as typed; back from the email leaves. */
  const back = () => {
    if (busy) return;
    if (step === "email") onClose();
    setStep("email");
    setSecret("");
    setNote(null);
    setError(null);
  };

  const refused = (refusal: unknown) =>
    setError(t(refusal instanceof SignInRefusedError ? refusal.key : SIGN_IN_GENERIC_KEY));

  const sendCode = async (again: boolean) => {
    const address = email.trim();
    if (busy) return;
    if (!EMAIL_SHAPE.test(address)) {
      setError(t("login.error_email_invalid"));
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const { next, sent } = await startEmailSignIn(address);
      setStep(next);
      setSecret("");
      setNote(next === "password" ? null : t(codeNoteKey(again, sent), { email: address }));
      // The wait restarts only for a code sent now: none is on its way otherwise.
      if (sent) codeSent();
    } catch (refusal) {
      // The provider can lose its response after accepting the message.
      if (!again && refusal instanceof SignInRefusedError &&
        (refusal.key === "login.error_code_unsent" || refusal.key === "common.unreachable")) {
        setStep("code");
        setSecret("");
      }
      refused(refusal);
    } finally {
      setBusy(false);
    }
  };

  const signIn = async (typed: string) => {
    // A code short of its digits would spend one of its tries for nothing.
    if (busy || !typed || (step === "code" && typed.length !== CODE_LENGTH)) return;
    setBusy(true);
    setError(null);
    try {
      // Signed in, the login screen is left for the chat and this page goes with it.
      await signInWithEmail(email.trim(), step === "code" ? { code: typed } : { password: typed });
    } catch (refusal) {
      if (step === "code" && refusal instanceof SignInRefusedError && CODE_SPENT.has(refusal.key)) setSecret("");
      refused(refusal);
    } finally {
      setBusy(false);
    }
  };

  const submit = () => void (step === "email" ? sendCode(false) : signIn(secret));

  return {
    step, email, setEmail, secret, setSecret, note, error, setError, busy, resendReady, back, sendCode, signIn, submit,
  };
}

/**
 * Email, then the code the server emailed to the account at it (`POST /auth/email/start`,
 * `POST /auth/email/code`). It makes no account: an address with none is told so by email, and
 * the page asks for the code either way, so it never says whether an address has an account.
 * The store-review address alone is asked its password (modules/account/review_login.py): App
 * Review and Play review cannot receive our codes. A refusal shows under the field, as the
 * sign-in buttons word it (`signInRefusal.ts`). Its Sign in is a sign-in tap like the buttons',
 * so the agreement line they sit over is repeated here, where the keyboard cannot hide it.
 */
export function EmailSignInPage({ visible, onClose }: Props) {
  const { t } = useTranslation();
  const theme = useTheme();
  const themed = useMemo(() => makeStyles(theme), [theme]);
  const flow = useEmailSignIn(onClose);
  const { step, busy, back, submit } = flow;
  // The layout lifts itself over the keyboard on iOS; Android resizes nothing (edge to edge).
  const keyboardHeight = useKeyboardHeight(Platform.OS === "android" && visible);

  return (
    <FullScreenModal visible={visible} onRequestClose={back}>
      <View style={[themed.page, { paddingBottom: keyboardHeight }]} testID="email-sign-in-page">
        <AuthScrollLayout footer={<AgreeLine style={themed.line} linkStyle={themed.link} />}>
          <View style={s.body}>
            <HeaderButton
              icon="arrow-left"
              onPress={back}
              disabled={busy}
              accessibilityLabel={t("common.back")}
              style={s.back}
            />
            <Text style={themed.title} accessibilityRole="header">{t("login.email_title")}</Text>
            <StepField flow={flow} />
            <Button
              title={t(step === "email" ? "login.email_next" : "login.email_submit")}
              size="lg"
              onPress={submit}
              loading={busy}
              disabled={busy}
            />
            {step === "code" ? (
              <Button
                title={t("login.code_resend")}
                variant="ghost"
                size="sm"
                onPress={() => void flow.sendCode(true)}
                disabled={busy || !flow.resendReady}
                style={s.link}
              />
            ) : null}
          </View>
        </AuthScrollLayout>
      </View>
    </FullScreenModal>
  );
}

/** The step's one field: the email, the emailed code (signing in at its sixth digit), or the
 * store-review password. */
function StepField({ flow }: { flow: ReturnType<typeof useEmailSignIn> }) {
  const { t } = useTranslation();
  const { step, email, secret, note, error, busy, submit } = flow;
  // The code field's cursor before a change: a code pasted beside typed digits is the code.
  const selection = useRef<CodeSelection>({ start: 0, end: 0 });
  return step === "email" ? (
    <TextField
      label={t("login.email_label")}
      helper={t("login.email_help")}
      value={email}
      onChangeText={(text) => {
        flow.setEmail(text);
        flow.setError(null);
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
      onSubmitEditing={submit}
      maxLength={254}
      editable={!busy}
      error={error}
    />
  ) : step === "code" ? (
    <TextField
      key="code"
      label={t("login.code_label")}
      helper={note ?? undefined}
      value={secret}
      onSelectionChange={(event) => { selection.current = event.nativeEvent.selection; }}
      onChangeText={(text) => {
        // The field stays editable while a code is checked (disabled, Android drops its focus and
        // keyboard, and a refused code left it to be tapped again; review of #3199): keys then
        // change nothing.
        if (busy) return;
        const digits = enteredCode(secret, text, selection.current);
        // A stray key on a full code changes nothing: nothing to send again (review of #3199).
        if (digits === secret) return;
        flow.setSecret(digits);
        flow.setError(null);
        if (digits.length === CODE_LENGTH) void flow.signIn(digits);
      }}
      autoFocus
      keyboardType="number-pad"
      autoComplete="one-time-code"
      textContentType="oneTimeCode"
      returnKeyType="go"
      onSubmitEditing={submit}
      // No maxLength: it cut a pasted " 042 817" to "042 8" before the spaces were dropped.
      error={error}
    />
  ) : (
    <TextField
      key="password"
      label={t("login.password_label")}
      value={secret}
      onChangeText={(text) => {
        flow.setSecret(text);
        flow.setError(null);
      }}
      autoFocus
      secureTextEntry
      autoCapitalize="none"
      autoCorrect={false}
      spellCheck={false}
      autoComplete="current-password"
      textContentType="password"
      returnKeyType="go"
      onSubmitEditing={submit}
      maxLength={1024}
      editable={!busy}
      error={error}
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
  body: { gap: Space.md },
  back: { alignSelf: "flex-start" },
});
