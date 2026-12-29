import { act, fireEvent, render } from "@testing-library/react-native";

import HelpScreen from "@/features/account/screens/HelpScreen";
import { rememberFailedCall } from "@/lib/api/failedCall";

let mockSession = 1;
const mockOpenUrl = jest.fn();
const mockReportError = jest.fn();
const mockReportWarning = jest.fn();
const mockSetString = jest.fn(async (_text: string) => true);
const mockConfig: { supportEmail: string | null } = { supportEmail: null };

jest.mock("expo-constants", () => ({
  expoConfig: { version: "2.3.4" },
  ExecutionEnvironment: { Bare: "bare", Standalone: "standalone", StoreClient: "storeClient" },
}));
jest.mock("expo-router", () => ({ Redirect: () => null, useFocusEffect: () => {}, router: { push: jest.fn() } }));
jest.mock("@/contexts/AuthContext", () => ({
  useAuth: () => ({ token: "tok", user: { id: "user-1", locale: "en" } }),
}));
jest.mock("@/contexts/actionFeedbackCore", () => ({ useActionFeedbackOptional: () => null }));
jest.mock("@/lib/config", () => ({
  get config() {
    return mockConfig;
  },
}));
jest.mock("@/lib/legalUrls", () => ({
  getLegalPrivacyUrl: () => "https://recall.test/privacy",
  getLegalTermsUrl: () => "https://recall.test/terms",
}));
jest.mock("@/lib/reportRecoverableError", () => ({
  reportRecoverableError: (...args: unknown[]) => mockReportError(...args),
  reportRecoverableWarning: (...args: unknown[]) => mockReportWarning(...args),
}));
jest.mock("@/lib/auth/session", () => ({ getSessionGeneration: () => mockSession }));
jest.mock("expo-clipboard", () => ({ setStringAsync: (text: string) => mockSetString(text) }));
jest.mock("@/lib/haptics", () => ({ notifySuccess: jest.fn() }));
jest.mock("@/lib/links/schemePolicy", () => ({
  openAllowedUrl: (...args: unknown[]) => mockOpenUrl(...args),
}));

beforeEach(() => {
  jest.clearAllMocks();
  mockConfig.supportEmail = null;
});

it("has one way to reach help: Contact support, written to the support address", async () => {
  mockConfig.supportEmail = "help@recall.test";
  mockOpenUrl.mockResolvedValue(true);
  const view = await render(<HelpScreen />);
  expect(view.queryByText("privacy.title")).toBeNull();
  expect(view.queryByText("settings.report_problem")).toBeNull();
  expect(view.queryByText("settings.send_feedback")).toBeNull();
  // The address is the email's, not the page's.
  expect(view.queryByText("help@recall.test")).toBeNull();
  await act(async () => {
    fireEvent.press(view.getByText("settings.contact_support"));
  });
  const url = mockOpenUrl.mock.calls[0][0] as string;
  expect(url.startsWith("mailto:help@recall.test?subject=settings.contact_support_subject&body=")).toBe(true);
  const body = decodeURIComponent(url.split("&body=")[1]);
  expect(body.startsWith("\r\n\r\n")).toBe(true); // room to write first
  expect(body).toContain("settings.about_version: 2.3.4");
  expect(body).toMatch(/\r\niOS \S+\r\n/);
  expect(body.endsWith("settings.support_reference: user-1")).toBe(true);
});

it("names the last call the API failed, so its log lines can be found", async () => {
  mockConfig.supportEmail = "help@recall.test";
  rememberFailedCall("mabc-123", mockSession);
  const view = await render(<HelpScreen />);
  await act(async () => {
    fireEvent.press(view.getByText("settings.contact_support"));
  });
  const url = decodeURIComponent(mockOpenUrl.mock.calls[0][0] as string);
  expect(url.endsWith("settings.support_reference: user-1 mabc-123")).toBe(true);
});

it("never names a call of the account signed in before", async () => {
  mockConfig.supportEmail = "help@recall.test";
  const before = mockSession;
  rememberFailedCall("mold-1", before);
  mockSession += 1;
  rememberFailedCall("mold-2", before); // its answer came after the sign-out
  const view = await render(<HelpScreen />);
  await act(async () => {
    fireEvent.press(view.getByText("settings.contact_support"));
  });
  expect(decodeURIComponent(mockOpenUrl.mock.calls[0][0] as string)).not.toContain("mold");
});

it("says support is not set up, instead of a share sheet that reaches nobody", async () => {
  const view = await render(<HelpScreen />);
  expect(view.getByText("settings.support_unavailable")).toBeTruthy();
  expect(view.queryByText("settings.contact_support")).toBeNull();
  expect(view.queryByText("settings.report_problem")).toBeNull();
  expect(view.queryByText("settings.send_feedback")).toBeNull();
});

it("shows no message when the phone has no mail app", async () => {
  mockConfig.supportEmail = "help@recall.test";
  mockOpenUrl.mockResolvedValue(false);
  const view = await render(<HelpScreen />);
  await act(async () => {
    fireEvent.press(view.getByText("settings.contact_support"));
  });
  expect(mockOpenUrl).toHaveBeenCalledTimes(1);
  expect(mockSetString).not.toHaveBeenCalled();
  expect(mockReportWarning).not.toHaveBeenCalled();
  expect(mockReportError).not.toHaveBeenCalled();
});
