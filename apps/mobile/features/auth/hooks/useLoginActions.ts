import { useCallback, useRef, useState } from "react";
import { Platform } from "react-native";
import { useTranslation } from "react-i18next";

import { useAuth } from "@/contexts/AuthContext";
import { useActionFeedbackOptional } from "@/contexts/actionFeedbackCore";
import { AccountExistsError } from "@/features/auth/model/accountExists";
import { isSignInUnreachable, SIGN_IN_GENERIC_KEY, SignInRefusedError } from "@/features/auth/model/signInRefusal";
import { formatAppleSignInError } from "@/lib/auth/apple";
import { isGoogleSignInConfigured, isGoogleWebClientConfigured } from "@/lib/config";
import { formatGoogleSignInError, isExpoGo } from "@/lib/auth/google";
import { tap } from "@/lib/haptics";
import { sayUnlessConnectionDown } from "@/lib/network/connectionLine";
import { alertDialog } from "@/ui/overlay/dialogs";

export type LoginProvider = "apple" | "google" | "dev";

/** Setup problems only a developer can fix. Their copy names commands and env vars, so a
 * release build shows the generic error instead (still logged to the console). */
const SETUP_ERROR_KEYS: Record<string, string> = {
  bundle_load_failed: "login.error_bundle",
  native_module_missing: "login.error_native_module",
  not_configured: "login.error_not_configured",
  android_oauth_setup: "login.error_android_google",
};

function setupErrorKey(key: string): string {
  return __DEV__ ? key : "login.error_generic";
}

/** What the person can do about it: a phone without Play services, an Apple ID signed out. */
const DEVICE_ERROR_KEYS: Record<string, string> = {
  play_services_missing: "login.error_play_services",
  apple_unavailable_device: "login.error_apple_unavailable_device",
};

/**
 * A failed sign-in said. One with no answer from Raylem, or a provider's own failure (Google's
 * or Apple's sheet fails first offline), waits for a connection check: down, the screen's line
 * already says so; up, it is said, unless another sign-in has started since. `busy` counts each
 * sign-in's start and end, so it is odd while one is under way.
 */
function sayFailure(error: unknown, message: string, show: (message: string) => void, busy: { current: number }): void {
  const refused = error instanceof AccountExistsError || (error instanceof SignInRefusedError && !isSignInUnreachable(error));
  const mine = busy.current; // odd: this sign-in, still under way
  if (refused) show(message);
  else sayUnlessConnectionDown(() => { if (busy.current <= mine + 1) show(message); });
}

export function useLoginActions() {
  const { signInWithApple, signInWithGoogle, signInWithDev } = useAuth();
  const { t } = useTranslation();
  const feedback = useActionFeedbackOptional();
  const busyRef = useRef(0);
  const [busyProvider, setBusyProvider] = useState<LoginProvider | null>(null);

  const showSignInError = useCallback(
    (message: string) => {
      if (feedback) feedback.error(message);
      else void alertDialog({ title: t("login.sign_in_failed"), message });
    },
    [feedback, t],
  );

  const signInErrorMessage = useCallback(
    (error: unknown, provider: Exclude<LoginProvider, "dev">) => {
      if (error instanceof AccountExistsError) {
        return error.signInWith === "apple"
          ? t("login.error_account_exists_apple")
          : t("login.error_account_exists_google");
      }
      if (error instanceof SignInRefusedError) return t(error.key);
      const key =
        provider === "google"
          ? formatGoogleSignInError(error)
          : formatAppleSignInError(error);
      if (key === "cancelled") return null;
      const setupKey = SETUP_ERROR_KEYS[key];
      if (setupKey) {
        if (!__DEV__) console.warn(`[auth] ${provider} sign-in setup error: ${key}`);
        return t(setupErrorKey(setupKey));
      }
      if (key === "generic" && __DEV__) console.warn(`[auth] ${provider} sign-in failed`, error);
      return t(DEVICE_ERROR_KEYS[key] ?? SIGN_IN_GENERIC_KEY);
    },
    [t],
  );

  const handleApple = useCallback(async () => {
    if (busyRef.current % 2) return;
    tap();
    busyRef.current += 1;
    setBusyProvider("apple");
    try {
      await signInWithApple();
    } catch (error) {
      const message = signInErrorMessage(error, "apple");
      if (message) sayFailure(error, message, showSignInError, busyRef);
    } finally {
      busyRef.current += 1;
      setBusyProvider(null);
    }
  }, [showSignInError, signInErrorMessage, signInWithApple]);

  const handleGoogle = useCallback(async () => {
    if (busyRef.current % 2) return;
    tap();
    if (isExpoGo()) {
      void alertDialog({
        title: t("login.google_unavailable_title"),
        message: t("login.google_unavailable_body"),
      });
      return;
    }
    if (!isGoogleWebClientConfigured()) {
      showSignInError(t(setupErrorKey("login.error_not_configured")));
      return;
    }
    if (Platform.OS === "ios" && !isGoogleSignInConfigured()) {
      showSignInError(t(setupErrorKey("login.error_not_configured")));
      return;
    }
    busyRef.current += 1;
    setBusyProvider("google");
    try {
      await signInWithGoogle();
    } catch (error) {
      const message = signInErrorMessage(error, "google");
      if (message) sayFailure(error, message, showSignInError, busyRef);
    } finally {
      busyRef.current += 1;
      setBusyProvider(null);
    }
  }, [showSignInError, signInErrorMessage, signInWithGoogle, t]);

  const handleDev = useCallback(async () => {
    if (busyRef.current % 2) return;
    tap();
    busyRef.current += 1;
    setBusyProvider("dev");
    try {
      await signInWithDev();
    } catch (error) {
      sayFailure(error, t(error instanceof SignInRefusedError ? error.key : SIGN_IN_GENERIC_KEY), showSignInError, busyRef);
    } finally {
      busyRef.current += 1;
      setBusyProvider(null);
    }
  }, [showSignInError, signInWithDev, t]);

  return {
    busyProvider,
    busy: busyProvider !== null,
    handleApple,
    handleGoogle,
    handleDev,
  };
}
