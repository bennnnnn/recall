// BUG FIX regression: LoginScreen used a single shared `busy` boolean for
// every sign-in button (Apple/Google/dev), so tapping ONE button made ALL
// visible buttons render their spinner simultaneously — reported live with a
// screenshot ("all buttons process instead of just the one that got
// pressed"). Native/config-heavy deps are stubbed so import-time stays safe,
// mirroring the mocking pattern established in components/__tests__.
import { act } from "react";
import { render, fireEvent } from "@testing-library/react-native";

import LoginScreen from "@/features/auth/screens/LoginScreen";
import { DEFAULT_ACCENT } from "@/lib/theme/accent";
import { setAccentSnapshot } from "@/lib/theme/accentRuntime";
import { lightTheme } from "@/lib/theme/colors";
import { touchTargetHeight } from "@/lib/__tests__/support/touchTarget";

// The agreement line's links are marked inside its one translated sentence: the real English.
jest.mock("react-i18next", () => {
  const en = jest.requireActual("@/lib/i18n/en.json") as Record<string, string>;
  return {
    useTranslation: () => ({
      t: (key: string) => (key === "login.agree_line" ? en[key] : key),
    }),
  };
});
// Who answers the chats, named (App Store 5.1.2(i)), before the links.
const AGREE_START = "By continuing, you agree that AI services like OpenAI and Anthropic answer your chats, and to the";
jest.mock("@/features/auth/api", () => ({ startEmailSignIn: jest.fn() }));
jest.mock("@/lib/haptics", () => ({
  tap: jest.fn(),
  selection: jest.fn(),
  notifySuccess: jest.fn(),
  notifyWarning: jest.fn(),
}));
jest.mock("expo-router", () => {
  const { Text } = jest.requireActual("react-native");
  return {
    Redirect: ({ href }: { href: string }) => <Text>{`redirect:${href}`}</Text>,
  };
});
jest.mock("expo-linear-gradient", () => {
  const { View } = jest.requireActual("react-native");
  return { LinearGradient: View };
});
jest.mock("@/lib/auth/apple", () => ({
  shouldShowAppleSignInButton: () => true,
  formatAppleSignInError: () => "generic",
}));
jest.mock("@/lib/auth/google", () => ({
  isExpoGo: () => false,
  formatGoogleSignInError: () => "generic",
}));
jest.mock("@/lib/config", () => ({
  config: { devAuthEnabled: false },
  isGoogleSignInConfigured: () => true,
  isGoogleWebClientConfigured: () => true,
}));
jest.mock("@/lib/legalUrls", () => ({
  getLegalPrivacyUrl: () => "https://example.com/privacy",
  getLegalTermsUrl: () => "https://example.com/terms",
}));

/** The screen past its first question: the ways in. */
async function renderWays(answer = "login.sign_up") {
  const view = await render(<LoginScreen />);
  await act(async () => { fireEvent.press(view.getByText(answer)); });
  return view;
}

let resolveApple: (() => void) | undefined;
let resolveGoogle: (() => void) | undefined;
let mockSignedIn: { token: string; user: { ai_data_consent_at?: string | null } } | null = null;

jest.mock("@/contexts/AuthContext", () => ({
  useAuth: () => ({
    token: null,
    user: null,
    ...mockSignedIn,
    loading: false,
    signInWithApple: () =>
      new Promise<void>((resolve) => {
        resolveApple = resolve;
      }),
    signInWithGoogle: () =>
      new Promise<void>((resolve) => {
        resolveGoogle = resolve;
      }),
    signInWithDev: () => Promise.resolve(),
    signInWithEmail: () => Promise.resolve(),
  }),
}));

let mockConnection: "online" | "no_internet" | "api_unreachable" = "online";
jest.mock("@/contexts/NetworkContext", () => ({
  useNetwork: () => ({ isOffline: mockConnection !== "online", status: mockConnection, recheck: jest.fn() }),
}));

describe("LoginScreen", () => {
  beforeEach(() => {
    mockConnection = "online";
    resolveApple = undefined;
    resolveGoogle = undefined;
    mockSignedIn = null;
  });

  it.each([
    ["login.sign_up", "login.sign_up"],
    ["login.have_account", "login.email_submit"],
  ])("asks first whether there is an account, then shows the ways in: %s", async (answer, title) => {
    const view = await render(<LoginScreen />);
    expect(view.getByText("app.name")).toBeOnTheScreen();
    expect(view.queryByText("login.apple")).toBeNull();
    await act(async () => { fireEvent.press(view.getByText(answer)); });
    expect(view.getByRole("header")).toHaveTextContent(title);
    expect(view.getByText("login.google")).toBeOnTheScreen();
    await act(async () => { fireEvent.press(view.getByText("login.email_link")); });
    expect(view.getByTestId("email-submit")).toHaveTextContent(title);
  });

  it("goes back to the question", async () => {
    const view = await renderWays("login.have_account");
    await act(async () => { fireEvent.press(view.getByLabelText("common.back")); });
    expect(view.getByText("login.have_account")).toBeOnTheScreen();
    expect(view.queryByText("login.apple")).toBeNull();
  });

  it("stays on the way in while a sign-in is under way, so a second one cannot start beside it", async () => {
    const view = await renderWays("login.have_account");
    await act(async () => { fireEvent.press(view.getByText("login.google")); });
    await act(async () => { fireEvent.press(view.getByLabelText("common.back")); });
    expect(view.queryByText("login.have_account")).toBeNull();
    await act(async () => { resolveGoogle?.(); });
    await act(async () => { fireEvent.press(view.getByLabelText("common.back")); });
    expect(view.getByText("login.have_account")).toBeOnTheScreen();
  });

  it("says in one sentence that continuing agrees to the outside AI services, with Terms and Privacy Policy as its links", async () => {
    // The tap that signs in is the agreement (features/auth/api.ts sends it with the
    // sign-in), so the line names who answers; the Privacy Policy says what they receive.
    const { getByRole, getByText, queryByText, toJSON } = await renderWays();
    expect(getByText(AGREE_START)).toBeOnTheScreen();
    expect(getByRole("link", { name: "login.terms" })).toHaveTextContent("Terms");
    expect(getByRole("link", { name: "login.privacy" })).toHaveTextContent("Privacy Policy");
    expect(queryByText(/third-party/i)).toBeNull();
    // A 12pt line is about 17pt tall; hitSlop makes each link a 44pt target.
    expect(touchTargetHeight(getByRole("link", { name: "login.terms" }))).toBeGreaterThanOrEqual(44);
    expect(touchTargetHeight(getByRole("link", { name: "login.privacy" }))).toBeGreaterThanOrEqual(44);
    const order = JSON.stringify(toJSON());
    const at = (text: string) => order.indexOf(`"${text}"`);
    expect(at("login.apple")).toBeLessThan(at("Terms"));
  });

  // The owner, 2026-12-07: a lost connection is never a popup, a quiet line where you act.
  it.each([
    ["no_internet", "common.no_internet"],
    ["api_unreachable", "common.api_unreachable"],
  ] as const)("says quietly over the ways in that the connection is down (%s), and nothing online", async (down, key) => {
    mockConnection = down;
    const view = await render(<LoginScreen />);
    expect(view.getByTestId("auth-scroll-footer")).toContainElement(view.getByTestId("connection-line"));
    expect(view.getByTestId("connection-line")).toHaveTextContent(key);
    mockConnection = "online";
    await view.rerender(<LoginScreen />);
    expect(view.queryByTestId("connection-line")).toBeNull();
  });

  it("pins the ways in and the agreement line under the hero, in indigo whatever the accent", async () => {
    // Galaxy S23, 2026-11-07: display zoom scrolled them under Android's navigation buttons,
    // and a Berry pick in Settings turned the sign-in pink.
    setAccentSnapshot("orchid");
    try {
      const { getByTestId, getByLabelText, getByText, toJSON } = await renderWays();
      const footer = getByTestId("auth-scroll-footer");
      expect(footer).toContainElement(getByLabelText("login.google"));
      expect(footer).toContainElement(getByText(AGREE_START));
      // The screen's root is its gradient (mocked as a View that keeps its props).
      const root = toJSON() as unknown as { props: { colors: string[] } };
      expect(root.props.colors[0]).toBe(lightTheme.primaryLight);
    } finally {
      setAccentSnapshot(DEFAULT_ACCENT);
    }
  });

  // The root stack's guard leaves sign-in once an account is in (components/AppStack.tsx), and
  // AiConsentRedirect sends one the server answered without the agreement to /consent; the
  // screen's own Redirect put a chat screen on top of the old account's (review 2026-11-27).
  it.each([null, "2026-10-19T12:00:00Z"])("draws nothing and redirects nowhere once signed in (consent %s)", async (consent) => {
    mockSignedIn = { token: "tok", user: { ai_data_consent_at: consent } };
    const { queryByText, toJSON } = await render(<LoginScreen />);
    expect(queryByText(/^redirect:/)).toBeNull();
    expect(toJSON()).toBeNull();
  });

  it("BUG FIX regression: only the tapped button shows its spinner, not every visible button", async () => {
    const { getByLabelText, getByText, queryByText } = await renderWays();

    // Both buttons rendered with their normal (non-busy) content.
    expect(getByLabelText("app.name")).toBeOnTheScreen();
    expect(getByText("login.apple")).toBeOnTheScreen();
    expect(getByText("login.google")).toBeOnTheScreen();

    await act(async () => {
      fireEvent.press(getByText("login.apple"));
    });

    // The tapped (Apple) button's label is replaced by its spinner...
    expect(queryByText("login.apple")).toBeNull();
    // ...but the Google button, which was never pressed, must still show its
    // own label/icon, not a spinner too.
    expect(getByText("login.google")).toBeOnTheScreen();

    await act(async () => {
      resolveApple?.();
    });
  });

  it("offers email sign-in as a quiet link under the buttons", async () => {
    const { getByText, getByLabelText, queryByLabelText, toJSON } = await renderWays();
    const order = JSON.stringify(toJSON());
    const at = (text: string) => order.indexOf(`"${text}"`);
    expect(at("login.google")).toBeLessThan(at("login.email_link"));
    expect(at("login.email_link")).toBeLessThan(at("Terms"));
    expect(queryByLabelText("login.email_label")).toBeNull();

    await act(async () => {
      fireEvent.press(getByText("login.email_link"));
    });
    expect(getByLabelText("login.email_label")).toBeOnTheScreen();
    expect(getByLabelText("login.password_label")).toBeOnTheScreen();
  });

  it("restores the tapped button's label after sign-in resolves", async () => {
    const { getByText, queryByText } = await renderWays();

    await act(async () => {
      fireEvent.press(getByText("login.google"));
    });
    expect(queryByText("login.google")).toBeNull();

    await act(async () => {
      resolveGoogle?.();
    });
    expect(getByText("login.google")).toBeOnTheScreen();
  });
});
