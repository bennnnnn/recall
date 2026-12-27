import { act, fireEvent, render } from "@testing-library/react-native";

import HelpScreen from "@/features/account/screens/HelpScreen";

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
  useAuth: () => ({ token: "tok", user: { locale: "en" } }),
}));
jest.mock("@/contexts/actionFeedbackCore", () => ({ useActionFeedbackOptional: () => null }));
jest.mock("@/hooks/useModels", () => ({ useModels: () => ({ isPaid: false }) }));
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
  for (const row of ["settings.contact_support"]) {
    mockOpenUrl.mockClear();
    await act(async () => {
      fireEvent.press(view.getByText(row));
    });
    const url = mockOpenUrl.mock.calls[0][0] as string;
    expect(url.startsWith("mailto:help@recall.test?subject=")).toBe(true);
    expect(decodeURIComponent(url)).toContain(`settings.contact_support_subject: ${row}`);
    expect(decodeURIComponent(url)).toContain("settings.about_version: 2.3.4");
  }
});

it("says support is not set up, instead of a share sheet that reaches nobody", async () => {
  const view = await render(<HelpScreen />);
  expect(view.getByText("settings.support_unavailable")).toBeTruthy();
  expect(view.queryByText("settings.contact_support")).toBeNull();
  expect(view.queryByText("settings.report_problem")).toBeNull();
  expect(view.queryByText("settings.send_feedback")).toBeNull();
});

it.each([
  ["no mail app", () => mockOpenUrl.mockResolvedValue(false)],
  ["a phone that refuses the link", () => mockOpenUrl.mockRejectedValue(new Error("no handler"))],
])("shows no message with %s", async (_name, arrange) => {
  mockConfig.supportEmail = "help@recall.test";
  arrange();
  const view = await render(<HelpScreen />);
  await act(async () => {
    fireEvent.press(view.getByText("settings.contact_support"));
  });
  expect(mockOpenUrl).toHaveBeenCalledTimes(1);
  expect(mockSetString).not.toHaveBeenCalled();
  expect(mockReportWarning).not.toHaveBeenCalled();
  expect(mockReportError).not.toHaveBeenCalled();
});
