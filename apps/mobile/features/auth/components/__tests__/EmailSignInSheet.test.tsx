import { act, fireEvent, render } from "@testing-library/react-native";

import type { EmailSecret } from "@/features/auth/api";
import { EmailSignInLink, EmailSignInSheet } from "@/features/auth/components/EmailSignInSheet";
import { SignInRefusedError } from "@/features/auth/model/signInRefusal";

jest.mock("react-native-safe-area-context", () => ({
  useSafeAreaInsets: () => ({ top: 0, bottom: 34, left: 0, right: 0 }),
}));
jest.mock("@/lib/theme/reduceMotion", () => ({ useReduceMotion: () => false }));
jest.mock("@/lib/haptics", () => ({ tap: jest.fn() }));
const mockSignInWithEmail = jest.fn<Promise<void>, [string, EmailSecret]>();
jest.mock("@/contexts/AuthContext", () => ({
  useAuth: () => ({ signInWithEmail: mockSignInWithEmail }),
}));
const mockStart = jest.fn<Promise<"code" | "password">, [string]>();
jest.mock("@/features/auth/api", () => ({ startEmailSignIn: (email: string) => mockStart(email) }));

beforeEach(() => {
  mockSignInWithEmail.mockReset();
  mockStart.mockReset().mockResolvedValue("code");
});

/** The sheet, its email typed and Continue pressed. */
async function sent(email = "  maya@example.com ") {
  const view = await render(<EmailSignInSheet visible onClose={jest.fn()} />);
  await fireEvent.changeText(view.getByLabelText("login.email_label"), email);
  await act(async () => {
    fireEvent.press(view.getByLabelText("login.email_next"));
  });
  return view;
}

it("is always on the login screen: anyone may have an account to get back into", async () => {
  const view = await render(<EmailSignInLink disabled={false} />);
  expect(view.getByText("login.email_link")).toBeOnTheScreen();
});

it("says what the email is for, and repeats the agreement line", async () => {
  const view = await render(<EmailSignInSheet visible onClose={jest.fn()} />);
  expect(view.getByText("login.email_help")).toBeOnTheScreen();
  // The test i18n answers each key with itself: the sentence is one plain run here.
  expect(view.getByText("login.agree_line")).toBeOnTheScreen();
});

it("asks for a code sent to the email typed, trimmed, and signs in with it", async () => {
  mockSignInWithEmail.mockResolvedValue();
  const view = await sent();
  expect(mockStart).toHaveBeenCalledWith("maya@example.com");
  expect(view.getByText("login.code_sent")).toBeOnTheScreen();
  await act(async () => {
    fireEvent.changeText(view.getByLabelText("login.code_label"), "042817");
  });
  expect(mockSignInWithEmail).toHaveBeenCalledWith("maya@example.com", { code: "042817" });
});

it("keeps only digits, and signs in at the sixth", async () => {
  const view = await sent();
  await act(async () => {
    fireEvent.changeText(view.getByLabelText("login.code_label"), "042 81");
  });
  expect(view.getByLabelText("login.code_label").props.value).toBe("04281");
  expect(mockSignInWithEmail).not.toHaveBeenCalled();
  await act(async () => {
    fireEvent.changeText(view.getByLabelText("login.code_label"), "042-8179");
  });
  expect(mockSignInWithEmail).toHaveBeenCalledTimes(1);
  expect(mockSignInWithEmail).toHaveBeenCalledWith("maya@example.com", { code: "042817" });
});

// "0" typed, then the code pasted from Mail at the cursor, sent "004281" and spent a try on it
// (review of #3199): the pasted code is the code.
it("signs in with a code pasted beside a digit already typed", async () => {
  mockSignInWithEmail.mockResolvedValue();
  const view = await sent();
  const field = view.getByLabelText("login.code_label");
  await act(async () => { fireEvent.changeText(field, "0"); });
  await act(async () => {
    fireEvent(field, "selectionChange", { nativeEvent: { selection: { start: 1, end: 1 } } });
    fireEvent.changeText(field, "0042817");
  });
  expect(mockSignInWithEmail).toHaveBeenCalledWith("maya@example.com", { code: "042817" });
});

it("takes the code from the phone's autofill, on the number pad", async () => {
  const view = await sent();
  const field = view.getByLabelText("login.code_label");
  expect(field.props.textContentType).toBe("oneTimeCode");
  expect(field.props.autoComplete).toBe("one-time-code");
  expect(field.props.keyboardType).toBe("number-pad");
  // A native maxLength cuts a paste before its spaces are dropped (" 042 817" lost its last
  // digit; review of #3199): the six digits are kept in code instead.
  expect(field.props.maxLength).toBeUndefined();
});

// Sign in with four digits spent one of the code's tries (review of #3199).
it("sends no code short of its six digits", async () => {
  const view = await sent();
  await act(async () => {
    fireEvent.changeText(view.getByLabelText("login.code_label"), "0428");
  });
  await act(async () => {
    fireEvent.press(view.getByLabelText("login.email_submit"));
  });
  await act(async () => {
    fireEvent(view.getByLabelText("login.code_label"), "submitEditing");
  });
  expect(mockSignInWithEmail).not.toHaveBeenCalled();
});

it("shows a wrong code's refusal under the code", async () => {
  mockSignInWithEmail.mockRejectedValue(new SignInRefusedError("login.error_code_wrong"));
  const view = await sent();
  await act(async () => {
    fireEvent.changeText(view.getByLabelText("login.code_label"), "111111");
  });
  expect(view.getByText("login.error_code_wrong")).toBeOnTheScreen();
  // Cleared, so Sign in does not send the same wrong code again (review of #3199).
  expect(view.getByLabelText("login.code_label").props.value).toBe("");
});

it("keeps the code typed when the sign-in failed for another reason", async () => {
  mockSignInWithEmail.mockRejectedValue(new SignInRefusedError("login.error_unavailable"));
  const view = await sent();
  await act(async () => {
    fireEvent.changeText(view.getByLabelText("login.code_label"), "111111");
  });
  expect(view.getByLabelText("login.code_label").props.value).toBe("111111");
});

it("sends a new code on asking, and says so", async () => {
  jest.useFakeTimers();
  const view = await sent();
  // The server sends one code a minute: the button waits it out (review of #3199).
  expect(view.getByLabelText("login.code_resend")).toBeDisabled();
  await act(async () => {
    jest.advanceTimersByTime(60_000);
  });
  expect(view.getByLabelText("login.code_resend")).toBeEnabled();
  await act(async () => {
    fireEvent.press(view.getByText("login.code_resend"));
  });
  expect(view.getByLabelText("login.code_resend")).toBeDisabled();
  jest.useRealTimers();
  expect(mockStart).toHaveBeenCalledTimes(2);
  expect(view.getByText("login.code_resent")).toBeOnTheScreen();
});

it("names a typo in the email before asking the server", async () => {
  const view = await sent("maya@example");
  expect(mockStart).not.toHaveBeenCalled();
  expect(view.getByText("login.error_email_invalid")).toBeOnTheScreen();
});

it("shows the start's refusal under the email", async () => {
  mockStart.mockRejectedValue(new SignInRefusedError("login.error_code_unsent"));
  const view = await sent();
  expect(view.getByText("login.error_code_unsent")).toBeOnTheScreen();
  expect(view.queryByLabelText("login.code_label")).toBeNull();
});

it("words any other failure as the generic sign-in line", async () => {
  mockStart.mockRejectedValue(new Error("offline"));
  const view = await sent();
  expect(view.getByText("login.error_generic")).toBeOnTheScreen();
});

it("asks the store-review address its password, as typed", async () => {
  mockStart.mockResolvedValue("password");
  mockSignInWithEmail.mockResolvedValue();
  const view = await sent("reviewer@raylem.app");
  expect(view.queryByLabelText("login.code_label")).toBeNull();
  await fireEvent.changeText(view.getByLabelText("login.password_label"), " pass word ");
  await act(async () => {
    fireEvent.press(view.getByLabelText("login.email_submit"));
  });
  expect(mockSignInWithEmail).toHaveBeenCalledWith("reviewer@raylem.app", { password: " pass word " });
});

it("shows the password's refusal under it", async () => {
  mockStart.mockResolvedValue("password");
  mockSignInWithEmail.mockRejectedValue(new SignInRefusedError("login.error_email_credentials"));
  const view = await sent("reviewer@raylem.app");
  await fireEvent.changeText(view.getByLabelText("login.password_label"), "wrong");
  await act(async () => {
    fireEvent(view.getByLabelText("login.password_label"), "submitEditing");
  });
  expect(view.getByText("login.error_email_credentials")).toBeOnTheScreen();
});

it("sends nothing while the password is empty", async () => {
  mockStart.mockResolvedValue("password");
  const view = await sent("reviewer@raylem.app");
  await act(async () => {
    fireEvent.press(view.getByLabelText("login.email_submit"));
  });
  expect(mockSignInWithEmail).not.toHaveBeenCalled();
});

it("starts again from the email after closing", async () => {
  const onClose = jest.fn();
  const view = await render(<EmailSignInSheet visible onClose={onClose} />);
  await fireEvent.changeText(view.getByLabelText("login.email_label"), "maya@example.com");
  await act(async () => {
    fireEvent.press(view.getByLabelText("login.email_next"));
  });
  await act(async () => {
    fireEvent.press(view.getByLabelText("common.cancel"));
  });
  expect(onClose).toHaveBeenCalled();
  expect(view.getByLabelText("login.email_label")).toBeOnTheScreen();
});
