import { Platform } from "react-native";
import { act, fireEvent, render } from "@testing-library/react-native";

import type { EmailEntry } from "@/features/auth/api";
import { EmailSignInLink, EmailSignInPage } from "@/features/auth/components/EmailSignInPage";
import { AccountExistsError } from "@/features/auth/model/accountExists";
import { SignInRefusedError } from "@/features/auth/model/signInRefusal";

jest.mock("react-native-safe-area-context", () => ({
  useSafeAreaInsets: () => ({ top: 0, bottom: 34, left: 0, right: 0 }),
}));
const mockReduceMotion = jest.fn(() => false);
jest.mock("@/lib/theme/reduceMotion", () => ({ useReduceMotion: () => mockReduceMotion() }));
const mockKeyboardHeight = jest.fn<number, [boolean]>(() => 0);
jest.mock("@/ui/hooks/useKeyboardHeight", () => ({
  useKeyboardHeight: (enabled: boolean) => mockKeyboardHeight(enabled),
}));
jest.mock("@/lib/haptics", () => ({ tap: jest.fn(), selection: jest.fn() }));
const mockSignInWithEmail = jest.fn<Promise<void>, [string, EmailEntry]>();
jest.mock("@/contexts/AuthContext", () => ({
  useAuth: () => ({ signInWithEmail: mockSignInWithEmail }),
}));
const mockSendCode = jest.fn<Promise<boolean>, [string]>();
jest.mock("@/features/auth/api", () => ({ sendPasswordCode: (email: string) => mockSendCode(email) }));

beforeEach(() => {
  mockSignInWithEmail.mockReset().mockResolvedValue();
  mockSendCode.mockReset().mockResolvedValue(true);
  mockKeyboardHeight.mockReturnValue(0);
  mockReduceMotion.mockReturnValue(false);
});
afterEach(() => jest.useRealTimers());

type View = Awaited<ReturnType<typeof render>>;
const EMAIL = "login.email_label";
const PASSWORD = "login.password_label";
const CODE = "login.code_label";
const NEW_PASSWORD = "login.new_password";

const open = (onClose = jest.fn()) => render(<EmailSignInPage visible onClose={onClose} />);
const type = (view: View, label: string, text: string) => act(async () => { fireEvent.changeText(view.getByLabelText(label), text); });
const submit = (view: View) => act(async () => { fireEvent.press(view.getByTestId("email-submit")); });
const pick = (view: View, step: "signup" | "signin") => fireEvent.press(view.getByTestId(`email-choice-${step}`));
const back = (view: View) => act(async () => { fireEvent.press(view.getByLabelText("common.back")); });

/** The page at the forgotten password's code, one sent. */
async function atCode(email = "  maya@example.com ") {
  const view = await open();
  await pick(view, "signin");
  await type(view, EMAIL, email);
  await act(async () => { fireEvent.press(view.getByText("login.forgot_password")); });
  await submit(view);
  return view;
}

it("is always on the login screen", async () => {
  const view = await render(<EmailSignInLink disabled={false} />);
  expect(view.getByText("login.email_link")).toBeOnTheScreen();
});

describe("creating an account or signing in", () => {
  it("shows both choices, and the title says which is on", async () => {
    const view = await open();
    expect(view.getByRole("header")).toHaveTextContent("login.sign_up");
    expect(view.getByTestId("email-choice-signin")).toBeOnTheScreen();
    await pick(view, "signin");
    expect(view.getByRole("header")).toHaveTextContent("login.email_submit");
  });

  it.each(["signup", "signin"] as const)("sends the email, trimmed, and the password as typed: %s", async (step) => {
    const view = await open();
    await pick(view, step);
    await type(view, EMAIL, "  maya@example.com ");
    await type(view, PASSWORD, " pass word ");
    await submit(view);
    expect(mockSignInWithEmail).toHaveBeenCalledWith("maya@example.com", { step, password: " pass word " });
    expect(mockSendCode).not.toHaveBeenCalled();
  });

  it("forgets the password and its error when left, and keeps the email", async () => {
    const view = await open();
    await pick(view, "signin");
    mockSignInWithEmail.mockRejectedValue(new SignInRefusedError("login.error_email_credentials"));
    await type(view, EMAIL, "maya@example.com");
    await type(view, PASSWORD, "wrong");
    await submit(view);
    expect(view.getByText("login.error_email_credentials")).toBeOnTheScreen();
    await back(view);
    expect(view.getByLabelText(PASSWORD).props.value).toBe("");
    expect(view.getByLabelText(EMAIL).props.value).toBe("maya@example.com");
    expect(view.queryByText("login.error_email_credentials")).toBeNull();
  });

  it("keeps what was typed when the choice changes", async () => {
    const view = await open();
    await type(view, EMAIL, "maya@example.com");
    await type(view, PASSWORD, "pass word");
    await pick(view, "signin");
    expect(view.getByLabelText(EMAIL).props.value).toBe("maya@example.com");
    expect(view.getByLabelText(PASSWORD).props.value).toBe("pass word");
  });

  it.each([
    ["signup", "maya@example", "pass word", "login.error_email_invalid"],
    ["signup", "maya@example.com", "short", "login.password_help"],
    ["signin", "maya@example.com", "", "login.error_password_missing"],
  ] as const)("asks the server nothing for %s with %s and %j", async (step, email, password, line) => {
    const view = await open();
    await pick(view, step);
    await type(view, EMAIL, email);
    await type(view, PASSWORD, password);
    await submit(view);
    expect(view.getByText(line)).toBeOnTheScreen();
    expect(mockSignInWithEmail).not.toHaveBeenCalled();
  });

  it("lets a password of any length sign in: only a new one has a least length", async () => {
    const view = await open();
    await pick(view, "signin");
    await type(view, EMAIL, "maya@example.com");
    await type(view, PASSWORD, "short");
    await submit(view);
    expect(mockSignInWithEmail).toHaveBeenCalled();
  });

  it.each([
    ["email", "login.error_account_exists_email", "login.email_submit"],
    ["apple", "login.error_account_exists_apple", "login.email_submit"],
    ["google", "login.error_account_exists_google", "login.sign_up"],
  ] as const)("says a taken address signs in with %s", async (way, line, title) => {
    mockSignInWithEmail.mockRejectedValue(new AccountExistsError(way));
    const view = await open();
    await type(view, EMAIL, "maya@example.com");
    await type(view, PASSWORD, "pass word");
    await submit(view);
    expect(view.getByText(line)).toBeOnTheScreen();
    expect(view.getByRole("header")).toHaveTextContent(title);
  });

  it.each([
    [new SignInRefusedError("login.error_email_credentials"), "login.error_email_credentials"],
    [new Error("offline"), "login.error_generic"],
  ])("shows a refusal under the password: %s", async (refusal, line) => {
    mockSignInWithEmail.mockRejectedValue(refusal);
    const view = await open();
    await pick(view, "signin");
    await type(view, EMAIL, "maya@example.com");
    await type(view, PASSWORD, "pass word");
    await submit(view);
    expect(view.getByText(line)).toBeOnTheScreen();
  });

  it("changes nothing typed while the server answers", async () => {
    let refuse: (refusal: unknown) => void = () => {};
    mockSignInWithEmail.mockImplementation(() => new Promise((_resolve, reject) => { refuse = reject; }));
    const view = await open();
    await type(view, EMAIL, "maya@example.com");
    await type(view, PASSWORD, "pass word");
    await submit(view);
    await type(view, PASSWORD, "other");
    // Still editable: disabled, Android drops the field's focus and keyboard (review of #3199).
    expect(view.getByLabelText(PASSWORD).props.editable).not.toBe(false);
    expect(view.getByLabelText(PASSWORD).props.value).toBe("pass word");
    await act(async () => { refuse(new Error("offline")); });
  });
});

describe("a forgotten password", () => {
  it("emails a code, then sets the new password with it", async () => {
    const view = await atCode();
    expect(mockSendCode).toHaveBeenCalledWith("maya@example.com");
    expect(view.getByText("login.code_sent")).toBeOnTheScreen();
    await type(view, CODE, "042 817");
    await type(view, NEW_PASSWORD, "new pass word");
    await submit(view);
    expect(mockSignInWithEmail).toHaveBeenCalledWith("maya@example.com", { step: "reset", code: "042817", password: "new pass word" });
  });

  // Four digits spent one of the code's tries (review of #3199).
  it("sends no code short of its six digits", async () => {
    const view = await atCode();
    await type(view, CODE, "0428");
    await type(view, NEW_PASSWORD, "new pass word");
    await submit(view);
    expect(view.getByText("login.error_code_short")).toBeOnTheScreen();
    expect(mockSignInWithEmail).not.toHaveBeenCalled();
  });

  // "0" typed, then the code pasted from Mail at the cursor (review of #3199).
  it("takes a code pasted beside a digit already typed", async () => {
    const view = await atCode();
    const field = view.getByLabelText(CODE);
    await type(view, CODE, "0");
    await act(async () => {
      fireEvent(field, "selectionChange", { nativeEvent: { selection: { start: 1, end: 1 } } });
      fireEvent.changeText(field, "0042817");
    });
    expect(view.getByLabelText(CODE).props.value).toBe("042817");
  });

  it("takes the code from the phone's autofill, on the number pad", async () => {
    const view = await atCode();
    expect(view.getByLabelText(CODE).props).toMatchObject({
      textContentType: "oneTimeCode", autoComplete: "one-time-code", keyboardType: "number-pad",
    });
    // A native maxLength cuts a paste before its spaces are dropped (review of #3199).
    expect(view.getByLabelText(CODE).props.maxLength).toBeUndefined();
  });

  it.each([
    ["login.error_code_wrong", ""],
    ["login.error_code_expired", ""],
    ["login.error_unavailable", "111111"],
  ])("after %s the code field holds %j", async (key, left) => {
    mockSignInWithEmail.mockRejectedValue(new SignInRefusedError(key));
    const view = await atCode();
    await type(view, CODE, "111111");
    await type(view, NEW_PASSWORD, "new pass word");
    await submit(view);
    expect(view.getByText(key)).toBeOnTheScreen();
    expect(view.getByLabelText(CODE).props.value).toBe(left);
    expect(view.getByLabelText(NEW_PASSWORD).props.value).toBe("new pass word");
  });

  it("sends a new code after a minute, and says so", async () => {
    jest.useFakeTimers();
    const view = await atCode();
    expect(view.getByLabelText("login.code_resend")).toBeDisabled();
    await act(async () => { jest.advanceTimersByTime(60_000); });
    await act(async () => { fireEvent.press(view.getByText("login.code_resend")); });
    expect(view.getByText("login.code_resent")).toBeOnTheScreen();
    expect(view.getByLabelText("login.code_resend")).toBeDisabled();
    expect(mockSendCode).toHaveBeenCalledTimes(2);
  });

  // It said a new code was sent when the last still worked (review of #3199).
  it("says to use the last code when none was sent, and starts no new wait", async () => {
    mockSendCode.mockResolvedValue(false);
    const view = await atCode();
    expect(view.getByText("login.code_last_works")).toBeOnTheScreen();
    expect(view.getByLabelText("login.code_resend")).toBeEnabled();
  });

  it("keeps what was typed when a new code could not be sent", async () => {
    mockSendCode.mockResolvedValueOnce(false);
    const view = await atCode();
    await type(view, CODE, "042");
    mockSendCode.mockRejectedValue(new SignInRefusedError("login.error_code_unsent"));
    await act(async () => { fireEvent.press(view.getByText("login.code_resend")); });
    expect(view.getByText("login.error_code_unsent")).toBeOnTheScreen();
    expect(view.getByLabelText(CODE).props.value).toBe("042");
  });

  it.each(["login.error_code_unsent", "common.unreachable"])("still takes a code that may arrive after %s", async (key) => {
    mockSendCode.mockRejectedValue(new SignInRefusedError(key));
    const view = await atCode();
    expect(view.getByText(key)).toBeOnTheScreen();
    expect(view.getByLabelText(CODE)).toBeOnTheScreen();
  });

  it("stays at the email for an address the server refuses", async () => {
    mockSendCode.mockRejectedValue(new SignInRefusedError("login.error_email_undeliverable"));
    const view = await atCode();
    expect(view.getByText("login.error_email_undeliverable")).toBeOnTheScreen();
    expect(view.queryByLabelText(CODE)).toBeNull();
  });
});

describe("the page", () => {
  it("goes back a step at a time, the email kept, then out", async () => {
    const onClose = jest.fn();
    const view = await open(onClose);
    await pick(view, "signin");
    await type(view, EMAIL, "maya@example.com");
    await act(async () => { fireEvent.press(view.getByText("login.forgot_password")); });
    await submit(view);
    await back(view);
    expect(view.getByText("login.forgot_help")).toBeOnTheScreen();
    await back(view);
    expect(view.getByLabelText(EMAIL).props.value).toBe("maya@example.com");
    expect(onClose).not.toHaveBeenCalled();
    await back(view);
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("keeps the agreement line on Android's keyboard, which resizes nothing", async () => {
    const os = Platform.OS;
    Platform.OS = "android";
    mockKeyboardHeight.mockReturnValue(300);
    const view = await open();
    expect(view.getByText("login.agree_line")).toBeOnTheScreen();
    expect(view.getByTestId("email-sign-in-page")).toHaveStyle({ paddingBottom: 300 });
    // The keyboard covers the system bar: no gap for it under the line.
    expect(view.getByTestId("auth-scroll-footer")).toHaveStyle({ paddingBottom: 12 });
    Platform.OS = os;
  });

  it.each([[true, "none"], [false, "slide"]] as const)("reduce motion %s: opens with %s", async (reduce, animation) => {
    mockReduceMotion.mockReturnValue(reduce);
    const view = await open();
    expect(view.getByTestId("full-screen-modal-page").parent?.props.animationType).toBe(animation);
  });
});
