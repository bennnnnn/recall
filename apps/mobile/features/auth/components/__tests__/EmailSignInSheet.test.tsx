import { act, fireEvent, render } from "@testing-library/react-native";

import {
  EMAIL_SIGN_IN_RETRY_MS,
  EmailSignInLink,
  EmailSignInSheet,
} from "@/features/auth/components/EmailSignInSheet";
import { reportDisconnected, reportReconnected } from "@/lib/network/reconnectRefresh";
import { SignInRefusedError } from "@/features/auth/model/signInRefusal";

jest.mock("react-native-safe-area-context", () => ({
  useSafeAreaInsets: () => ({ top: 0, bottom: 34, left: 0, right: 0 }),
}));
jest.mock("@/lib/theme/reduceMotion", () => ({ useReduceMotion: () => false }));
jest.mock("@/lib/haptics", () => ({ tap: jest.fn() }));
const mockSignInWithEmail = jest.fn<Promise<void>, [string, string]>();
jest.mock("@/contexts/AuthContext", () => ({
  useAuth: () => ({ signInWithEmail: mockSignInWithEmail }),
}));

const mockOffered = jest.fn<Promise<boolean | null>, []>();
jest.mock("@/features/auth/api", () => ({ emailSignInOffered: () => mockOffered() }));

beforeEach(() => mockSignInWithEmail.mockReset());

it.each([
  ["on", true],
  ["off", false],
])("shows the login screen's email link only while the server has the review sign-in %s", async (_label, on) => {
  mockOffered.mockResolvedValue(on);
  const view = await render(<EmailSignInLink disabled={false} />);
  await act(async () => {});
  expect(view.queryByText("login.email_link") != null).toBe(on);
});

it("asks again while the API gives no answer, and shows the link once it says yes", async () => {
  jest.useFakeTimers();
  try {
    mockOffered.mockResolvedValueOnce(null).mockResolvedValueOnce(true);
    const view = await render(<EmailSignInLink disabled={false} />);
    await act(async () => {});
    expect(view.queryByText("login.email_link")).toBeNull();
    await act(async () => {
      jest.advanceTimersByTime(EMAIL_SIGN_IN_RETRY_MS);
    });
    expect(view.getByText("login.email_link")).toBeOnTheScreen();
  } finally {
    jest.useRealTimers();
  }
});

async function fill(email: string, password: string) {
  const view = await render(<EmailSignInSheet visible onClose={jest.fn()} />);
  await fireEvent.changeText(view.getByLabelText("login.email_label"), email);
  await fireEvent.changeText(view.getByLabelText("login.password_label"), password);
  return view;
}

it("signs in with the email typed, trimmed, and the password as typed", async () => {
  mockSignInWithEmail.mockResolvedValue();
  const view = await fill("  reviewer@raylem.app ", " pass word ");
  await act(async () => {
    fireEvent.press(view.getByLabelText("login.email_submit"));
  });
  expect(mockSignInWithEmail).toHaveBeenCalledWith("reviewer@raylem.app", " pass word ");
});

it("shows the server's refusal under the password", async () => {
  mockSignInWithEmail.mockRejectedValue(new SignInRefusedError("login.error_email_credentials"));
  const view = await fill("reviewer@raylem.app", "wrong");
  await act(async () => {
    fireEvent(view.getByLabelText("login.password_label"), "submitEditing");
  });
  expect(view.getByText("login.error_email_credentials")).toBeOnTheScreen();
});

it("words any other failure as the generic sign-in line", async () => {
  mockSignInWithEmail.mockRejectedValue(new Error("offline"));
  const view = await fill("reviewer@raylem.app", "pw");
  await act(async () => {
    fireEvent.press(view.getByLabelText("login.email_submit"));
  });
  expect(view.getByText("login.error_generic")).toBeOnTheScreen();
});

it("moves from the email to the password on Next, and repeats the agreement line", async () => {
  const view = await render(<EmailSignInSheet visible onClose={jest.fn()} />);
  // The test i18n answers each key with itself: the sentence is one plain run here.
  expect(view.getByText("login.agree_line")).toBeOnTheScreen();
  expect(view.getByLabelText("login.email_label").props.submitBehavior).toBe("submit");
});

it("sends nothing while a field is empty", async () => {
  const view = await fill("reviewer@raylem.app", "");
  await act(async () => {
    fireEvent.press(view.getByLabelText("login.email_submit"));
  });
  expect(mockSignInWithEmail).not.toHaveBeenCalled();
});

it("asks again once the API is back after an outage", async () => {
  jest.useFakeTimers();
  try {
    mockOffered.mockResolvedValueOnce(false).mockResolvedValueOnce(true);
    const view = await render(<EmailSignInLink disabled={false} />);
    await act(async () => {});
    expect(view.queryByText("login.email_link")).toBeNull();
    await act(async () => {
      reportDisconnected();
      reportReconnected();
      // Past the reconnect's spread (0–10 s).
      jest.advanceTimersByTime(10_000);
    });
    expect(view.getByText("login.email_link")).toBeOnTheScreen();
  } finally {
    jest.useRealTimers();
  }
});
