import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";

import { useAuth } from "@/contexts/AuthContext";
import { sendPasswordCode, type EmailEntry } from "@/features/auth/api";
import { AccountExistsError } from "@/features/auth/model/accountExists";
import { accountExistsKey } from "@/features/auth/model/accountExistsKey";
import { CODE_LENGTH } from "@/features/auth/model/codeEntry";
import { SIGN_IN_GENERIC_KEY, SignInRefusedError } from "@/features/auth/model/signInRefusal";

/** Something before an @ and a dotted domain after it: the server's own check
 * (`EmailSignUpRequest`), so a typo is named here, not refused as a failed sign-in. */
const EMAIL_SHAPE = /^[^@\s]+@[^@\s.]+(\.[^@\s.]+)+$/;
/** The server's `PASSWORD_MIN_CHARS`, for a password being chosen. */
const PASSWORD_MIN = 8;
// A code these answers end is no use typed again: the field clears for the next one.
const CODE_SPENT = new Set(["login.error_code_wrong", "login.error_code_expired"]);
// The email provider can lose its answer after taking the message: the code may still arrive.
const CODE_MAY_ARRIVE = new Set(["login.error_code_unsent", "common.unreachable"]);

/** What the page asks: a new account, a sign-in, the address of a forgotten password, or the
 * code emailed to it with the new password. */
export type EmailStep = AccountChoice | "forgot" | "reset";
/** The login screen's first question: a new account, or one the user has. */
export type AccountChoice = "signup" | "signin";
type Field = "email" | "code" | "password";

/** The line over the code field: a code sent now, sent again, or none sent because the last
 * still works (review of #3199: it said a new code was sent when none was). */
function codeNoteKey(again: boolean, sent: boolean): string {
  if (!sent) return "login.code_last_works";
  return again ? "login.code_resent" : "login.code_sent";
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

/** The first field the step cannot be sent with, and the line that says why. */
function missingField(step: EmailStep, { email, code, password }: Record<Field, string>): { field: Field; key: string } | null {
  if (!EMAIL_SHAPE.test(email.trim())) return { field: "email", key: "login.error_email_invalid" };
  if (step === "forgot") return null;
  // Short of its digits, it would spend one of the code's tries for nothing.
  if (step === "reset" && code.length !== CODE_LENGTH) return { field: "code", key: "login.error_code_short" };
  if (step === "signin") return password ? null : { field: "password", key: "login.error_password_missing" };
  return password.length < PASSWORD_MIN ? { field: "password", key: "login.password_help" } : null;
}

/** The email page's steps and what each sends. */
export function useEmailSignIn(choice: AccountChoice, onClose: () => void) {
  const { t } = useTranslation();
  const { signInWithEmail } = useAuth();
  const [step, setStep] = useState<EmailStep>(choice);
  const [values, setValues] = useState<Record<Field, string>>({ email: "", code: "", password: "" });
  const [note, setNote] = useState<string | null>(null);
  const [error, setError] = useState<{ field: Field; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [resendReady, codeSent] = useResendWait(values.email);

  const change = (field: Field, text: string) => {
    setValues((current) => ({ ...current, [field]: text }));
    setError(null);
  };
  // The page stays mounted: a password left in it would be there when it opens again.
  // An address found to have an account turned a sign-up to signing in: the next opening asks afresh.
  const leave = () => { change("password", ""); setStep(choice); onClose(); };

  /** Another step, with the email as typed and no password: a new one is typed for a code. */
  const goTo = (next: "signin" | "forgot") => {
    if (busy) return;
    setStep(next);
    setError(null);
    if (next === "forgot") setValues((current) => ({ ...current, code: "", password: "" }));
  };

  const back = () => {
    if (busy) return;
    if (step === "reset") goTo("forgot");
    else if (step === "forgot") goTo("signin");
    else leave();
  };

  const refused = (refusal: unknown, field: Field) =>
    setError({ field, text: t(refusal instanceof SignInRefusedError ? refusal.key : SIGN_IN_GENERIC_KEY) });

  const sendCode = async (again: boolean) => {
    const email = values.email.trim();
    setBusy(true);
    setError(null);
    const showCode = () => {
      setStep("reset");
      if (!again) setValues((current) => ({ ...current, code: "", password: "" }));
    };
    try {
      const sent = await sendPasswordCode(email);
      showCode();
      setNote(t(codeNoteKey(again, sent), { email }));
      // The wait restarts only for a code sent now: none is on its way otherwise.
      if (sent) codeSent();
    } catch (refusal) {
      const mayArrive = refusal instanceof SignInRefusedError && CODE_MAY_ARRIVE.has(refusal.key);
      if (mayArrive && !again) {
        setNote(null);
        showCode();
      }
      refused(refusal, again || mayArrive ? "code" : "email");
    } finally {
      setBusy(false);
    }
  };

  const enter = async (entry: EmailEntry) => {
    setBusy(true);
    setError(null);
    try {
      // Signed in, the login screen is left for the chat and this page goes with it.
      await signInWithEmail(values.email.trim(), entry);
    } catch (refusal) {
      if (refusal instanceof AccountExistsError) {
        // The address has an account: the page turns to signing in to it, unless that is Google's.
        if (refusal.signInWith !== "google") setStep("signin");
        setError({ field: "email", text: t(accountExistsKey(refusal.signInWith)) });
        return;
      }
      if (refusal instanceof SignInRefusedError && CODE_SPENT.has(refusal.key)) {
        setValues((current) => ({ ...current, code: "" }));
        refused(refusal, "code");
      } else refused(refusal, "password");
    } finally {
      setBusy(false);
    }
  };

  const submit = () => {
    if (busy) return;
    const { code, password } = values;
    const missing = missingField(step, values);
    if (missing) setError({ field: missing.field, text: t(missing.key) });
    else if (step === "forgot") void sendCode(false);
    else void enter(step === "reset" ? { step, code, password } : { step, password });
  };

  const resend = () => {
    if (!busy) void sendCode(true);
  };

  return { step, goTo, values, change, note, error, busy, resendReady, back, resend, submit };
}
