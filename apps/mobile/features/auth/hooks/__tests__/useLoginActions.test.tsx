import { act, renderHook } from "@testing-library/react-native";
import { Alert, Platform } from "react-native";

import { AccountExistsError } from "@/features/auth/model/accountExists";
import { SignInRefusedError, signInUnreachable } from "@/features/auth/model/signInRefusal";
import { registerConnectionCheck } from "@/lib/network/connectionLine";
import { useLoginActions } from "@/features/auth/hooks/useLoginActions";
import { formatAppleSignInError, shouldShowAppleSignInButton } from "@/lib/auth/apple";
import {
  isGoogleSignInConfigured,
  isGoogleWebClientConfigured,
} from "@/lib/config";
import { formatGoogleSignInError, isExpoGo } from "@/lib/auth/google";

const mockApple = jest.fn();
const mockGoogle = jest.fn();
const mockDev = jest.fn();
const mockFeedback = { error: jest.fn() };

jest.mock("@/contexts/AuthContext", () => ({
  useAuth: () => ({
    signInWithApple: mockApple,
    signInWithGoogle: mockGoogle,
    signInWithDev: mockDev,
  }),
}));
jest.mock("@/contexts/actionFeedbackCore", () => ({
  useActionFeedbackOptional: () => mockFeedback,
}));
jest.mock("@/lib/haptics", () => ({ tap: jest.fn() }));
jest.mock("@/lib/auth/apple", () => ({
  formatAppleSignInError: jest.fn(),
  shouldShowAppleSignInButton: jest.fn(),
}));
jest.mock("@/lib/auth/google", () => ({
  formatGoogleSignInError: jest.fn(),
  isExpoGo: jest.fn(),
}));
jest.mock("@/lib/config", () => ({
  isGoogleSignInConfigured: jest.fn(),
  isGoogleWebClientConfigured: jest.fn(),
}));

function deferred() {
  let resolve!: () => void;
  const promise = new Promise<void>((done) => {
    resolve = done;
  });
  return { promise, resolve };
}

beforeEach(() => {
  jest.clearAllMocks();
  jest.replaceProperty(Platform, "OS", "ios");
  jest.mocked(isExpoGo).mockReturnValue(false);
  jest.mocked(isGoogleSignInConfigured).mockReturnValue(true);
  jest.mocked(isGoogleWebClientConfigured).mockReturnValue(true);
  jest.mocked(formatAppleSignInError).mockReturnValue("generic");
  jest.mocked(formatGoogleSignInError).mockReturnValue("generic");
  jest.mocked(shouldShowAppleSignInButton).mockReturnValue(true);
  mockApple.mockResolvedValue(undefined);
  mockGoogle.mockResolvedValue(undefined);
  mockDev.mockResolvedValue(undefined);
});

afterEach(() => jest.restoreAllMocks());

it.each([
  ["apple", "handleApple", mockApple],
  ["google", "handleGoogle", mockGoogle],
  ["dev", "handleDev", mockDev],
] as const)("tracks only the active %s provider", async (provider, action, signIn) => {
  const pending = deferred();
  signIn.mockReturnValueOnce(pending.promise);
  const { result } = await renderHook(useLoginActions);

  let request!: Promise<void>;
  await act(async () => {
    request = result.current[action]();
    await Promise.resolve();
  });
  expect(result.current.busy).toBe(true);
  expect(result.current.busyProvider).toBe(provider);

  await act(async () => {
    pending.resolve();
    await request;
  });
  expect(result.current.busy).toBe(false);
  expect(result.current.busyProvider).toBeNull();
});

it.each([
  ["bundle_load_failed", "login.error_bundle"],
  ["native_module_missing", "login.error_native_module"],
  ["not_configured", "login.error_not_configured"],
  ["android_oauth_setup", "login.error_android_google"],
  ["generic", "login.error_generic"],
  ["play_services_missing", "login.error_play_services"],
  // The SDK's own English was shown as it came, in every language.
  ["provider detail", "login.error_generic"],
] as const)("maps Google error %s to %s", async (providerError, expected) => {
  jest.mocked(formatGoogleSignInError).mockReturnValue(providerError);
  mockGoogle.mockRejectedValueOnce(new Error("failed"));
  const { result } = await renderHook(useLoginActions);

  await act(async () => result.current.handleGoogle());

  expect(mockFeedback.error).toHaveBeenCalledWith(expected);
});

describe("in a release build", () => {
  const devHolder = globalThis as unknown as { __DEV__?: boolean };
  const originalDev = devHolder.__DEV__;
  beforeEach(() => {
    devHolder.__DEV__ = false;
    jest.spyOn(console, "warn").mockImplementation(() => undefined);
  });
  afterEach(() => {
    devHolder.__DEV__ = originalDev;
  });

  it.each(["bundle_load_failed", "native_module_missing", "not_configured", "android_oauth_setup"])(
    "shows the generic error, not setup steps, for %s",
    async (providerError) => {
      jest.mocked(formatGoogleSignInError).mockReturnValue(providerError);
      mockGoogle.mockRejectedValueOnce(new Error("failed"));
      const { result } = await renderHook(useLoginActions);

      await act(async () => result.current.handleGoogle());

      expect(mockFeedback.error).toHaveBeenCalledWith("login.error_generic");
    },
  );

  it("shows the generic error when Google sign-in has no client id", async () => {
    jest.mocked(isGoogleWebClientConfigured).mockReturnValue(false);
    const { result } = await renderHook(useLoginActions);

    await act(async () => result.current.handleGoogle());

    expect(mockGoogle).not.toHaveBeenCalled();
    expect(mockFeedback.error).toHaveBeenCalledWith("login.error_generic");
  });
});

it("tells an iPhone without an Apple Account signed in what to do, translated", async () => {
  jest.mocked(formatAppleSignInError).mockReturnValue("apple_unavailable_device");
  mockApple.mockRejectedValueOnce(new Error("Sign in with Apple is not available on this device."));
  const { result } = await renderHook(useLoginActions);

  await act(async () => result.current.handleApple());

  expect(mockFeedback.error).toHaveBeenCalledWith("login.error_apple_unavailable_device");
});

it("does not report a cancelled provider flow", async () => {
  jest.mocked(formatAppleSignInError).mockReturnValue("cancelled");
  mockApple.mockRejectedValueOnce(new Error("cancelled"));
  const { result } = await renderHook(useLoginActions);

  await act(async () => result.current.handleApple());

  expect(mockFeedback.error).not.toHaveBeenCalled();
});

it("keeps a second provider from starting while one is pending", async () => {
  const pending = deferred();
  mockApple.mockReturnValueOnce(pending.promise);
  const { result } = await renderHook(useLoginActions);

  let request!: Promise<void>;
  await act(async () => {
    request = result.current.handleApple();
    await result.current.handleGoogle();
  });
  expect(mockGoogle).not.toHaveBeenCalled();

  await act(async () => {
    pending.resolve();
    await request;
  });
});

it.each([
  ["handleGoogle", mockGoogle, "apple", "login.error_account_exists_apple"],
  ["handleApple", mockApple, "google", "login.error_account_exists_google"],
] as const)(
  "%s names the earlier sign-in when the email already has an account",
  async (action, signIn, signInWith, message) => {
    signIn.mockRejectedValueOnce(new AccountExistsError(signInWith));
    const { result } = await renderHook(useLoginActions);

    await act(async () => result.current[action]());

    expect(mockFeedback.error).toHaveBeenCalledWith(message);
  },
);

// Android shows no Apple button: "Continue with Apple" asked for one it cannot show (auth review,
// 2026-12-21). The account is reached where Apple's sign-in is.
it("sends an Apple account to an iPhone or iPad on a phone with no Apple button", async () => {
  jest.replaceProperty(Platform, "OS", "android");
  jest.mocked(shouldShowAppleSignInButton).mockReturnValue(false);
  mockGoogle.mockRejectedValueOnce(new AccountExistsError("apple"));
  const { result } = await renderHook(useLoginActions);
  await act(async () => result.current.handleGoogle());
  expect(mockFeedback.error).toHaveBeenCalledWith("login.error_account_exists_apple_elsewhere");
});

// An iPhone build with no Apple button (Expo Go, `ios:sim`) is no reason to send the user to an
// iPhone (review of #3197).
it("never sends an Apple account to an iPhone while on one", async () => {
  jest.mocked(shouldShowAppleSignInButton).mockReturnValue(false);
  mockGoogle.mockRejectedValueOnce(new AccountExistsError("apple"));
  const { result } = await renderHook(useLoginActions);
  await act(async () => result.current.handleGoogle());
  expect(mockFeedback.error).toHaveBeenCalledWith("login.error_account_exists_apple");
});

it.each([
  ["handleGoogle", mockGoogle, "common.rate_limited"],
  ["handleApple", mockApple, "login.error_apple_email_missing"],
  ["handleDev", mockDev, "login.error_unavailable"],
] as const)("%s shows the refusal's own translated line", async (action, signIn, key) => {
  // The server's words are English: the screen showed them as they came, in every language.
  signIn.mockRejectedValueOnce(new SignInRefusedError(key));
  const { result } = await renderHook(useLoginActions);

  await act(async () => result.current[action]());

  expect(mockFeedback.error).toHaveBeenCalledWith(key);
  expect(formatGoogleSignInError).not.toHaveBeenCalled();
  expect(formatAppleSignInError).not.toHaveBeenCalled();
});

it("shows dev login's other failures as the generic line, not their English", async () => {
  // It showed the server's raw JSON body, or the error's own English.
  mockDev.mockRejectedValueOnce(new Error('{"detail":"Dev auth disabled"}'));
  const { result } = await renderHook(useLoginActions);

  await act(async () => result.current.handleDev());

  expect(mockFeedback.error).toHaveBeenCalledWith("login.error_generic");
});

it("preserves the Expo Go Google availability alert", async () => {
  jest.mocked(isExpoGo).mockReturnValue(true);
  jest.spyOn(Alert, "alert").mockImplementation(() => {});
  const { result } = await renderHook(useLoginActions);

  await act(async () => result.current.handleGoogle());

  expect(Alert.alert).toHaveBeenCalledWith(
    "login.google_unavailable_title",
    "login.google_unavailable_body",
  );
  expect(mockGoogle).not.toHaveBeenCalled();
});

// The owner, 2026-12-07: a lost connection is never a popup; the login screen's line says it.
it.each([
  ["down", "no_internet", 0],
  ["up", "online", 1],
] as const)("with the connection %s (%s), a sign-in that got no answer is said %i time(s)", async (_, found, said) => {
  const release = registerConnectionCheck(() => Promise.resolve(found));
  try {
    mockGoogle.mockRejectedValueOnce(signInUnreachable());
    const { result } = await renderHook(useLoginActions);
    await act(async () => {
      await result.current.handleGoogle();
      await Promise.resolve();
    });
    expect(mockFeedback.error).toHaveBeenCalledTimes(said);
    if (said) expect(mockFeedback.error).toHaveBeenCalledWith("common.unreachable");
  } finally {
    release();
  }
});

// Google's SDK fails first offline, with its own error ("generic" here): the line says it.
it.each([
  ["down", "no_internet", 0],
  ["up", "online", 1],
] as const)("with the connection %s (%s), Google's own failure is said %i time(s)", async (_, found, said) => {
  const release = registerConnectionCheck(() => Promise.resolve(found));
  try {
    mockGoogle.mockRejectedValueOnce(new Error("NETWORK_ERROR"));
    const { result } = await renderHook(useLoginActions);
    await act(async () => {
      await result.current.handleGoogle();
      await Promise.resolve();
    });
    expect(mockFeedback.error).toHaveBeenCalledTimes(said);
  } finally {
    release();
  }
});

// A check still on its way when another sign-in starts: its failure is not said over the new one.
it("says nothing for an earlier sign-in once another has started", async () => {
  let answer: (status: "online") => void = () => {};
  const release = registerConnectionCheck(() => new Promise((resolve) => { answer = resolve; }));
  try {
    mockGoogle.mockRejectedValueOnce(signInUnreachable());
    const pending = deferred();
    const { result } = await renderHook(useLoginActions);
    await act(async () => { await result.current.handleGoogle(); });
    mockGoogle.mockReturnValueOnce(pending.promise);
    let second!: Promise<void>;
    await act(async () => { second = result.current.handleGoogle(); await Promise.resolve(); });
    await act(async () => { answer("online"); await Promise.resolve(); });
    expect(mockFeedback.error).not.toHaveBeenCalled();
    await act(async () => { pending.resolve(); await second; });
  } finally {
    release();
  }
});

// A refusal, or a phone that cannot sign in this way, is said at once, the connection down or not.
it.each([
  ["an account that exists", () => new AccountExistsError("apple"), "login.error_account_exists_apple"],
  ["a refusal", () => new SignInRefusedError("common.rate_limited"), "common.rate_limited"],
  ["no Play services", () => new Error("play services"), "login.error_play_services"],
])("says %s at once, even with the connection down", async (_label, failure, key) => {
  const check = jest.fn(() => new Promise<"no_internet">(() => {}));
  const release = registerConnectionCheck(check);
  try {
    jest.mocked(formatGoogleSignInError).mockReturnValue("play_services_missing");
    mockGoogle.mockRejectedValueOnce(failure());
    const { result } = await renderHook(useLoginActions);
    await act(async () => { await result.current.handleGoogle(); });
    expect(mockFeedback.error).toHaveBeenCalledWith(key);
    expect(check).not.toHaveBeenCalled();
  } finally {
    release();
  }
});
