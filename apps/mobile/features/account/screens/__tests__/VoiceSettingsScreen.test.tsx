import { act, fireEvent, render, waitFor } from "@testing-library/react-native";

import VoiceSettingsScreen from "@/features/account/screens/VoiceSettingsScreen";
import { getTtsModel } from "@/features/speech/model/ttsPreference";

const mockUpdateUser = jest.fn();
const mockSetTtsModel = jest.fn();
let mockReplyVoice: string | null = null;
let mockReplyHeard = "af_heart";
let mockLocale = "en";
let mockFeatures = ["speech_tts", "live_talk"];
const mockPreviewVoice = jest.fn();

function mockUser() {
  return {
    reply_voice: mockReplyVoice,
    reply_voice_heard: mockReplyHeard,
    locale: mockLocale,
    features: mockFeatures,
  };
}

jest.mock("expo-router", () => ({ Redirect: () => null, useFocusEffect: () => {}, router: { push: jest.fn() } }));
jest.mock("@/contexts/AuthContext", () => ({
  useAuth: () => ({ token: "tok", user: mockUser(), updateUser: mockUpdateUser }),
  useAuthUserReader: () => () => mockUser(),
}));
jest.mock("@/features/speech/model/voicePreview", () => ({
  previewVoice: (...args: unknown[]) => mockPreviewVoice(...args),
}));
jest.mock("@/contexts/actionFeedbackCore", () => ({ useActionFeedbackOptional: () => null }));
jest.mock("@/features/billing/components/UpgradeSheet", () => {
  const { Text } = jest.requireActual("react-native") as typeof import("react-native");
  return {
    UpgradeSheet: ({ visible, source }: { visible: boolean; source?: string }) =>
      visible ? <Text testID="plans-page">{source}</Text> : null,
  };
});
jest.mock("@/features/speech/model/ttsPreference", () => ({
  TTS_DEVICE_MODEL: "device",
  TTS_CLOUD_MODEL: "cloud",
  getTtsModel: jest.fn(async () => "cloud"),
  setTtsModel: (...args: unknown[]) => mockSetTtsModel(...args),
}));

beforeEach(() => {
  jest.clearAllMocks();
  mockReplyVoice = null;
  mockReplyHeard = "af_heart";
  mockLocale = "en";
  mockFeatures = ["speech_tts", "live_talk"];
  mockUpdateUser.mockResolvedValue(undefined);
});

// The owner, 2026-12-06: no speed (read-aloud plays at 1×). One voice for Listen and live talk.
it("has one voice row and no speed row", async () => {
  const view = await render(<VoiceSettingsScreen />);
  // Each voice row is labelled by its key and the voice it holds ("settings.voice_reply, Heart").
  expect(view.getAllByLabelText(/^settings\.voice_\w+, /).map((row) => row.props.accessibilityLabel)).toEqual([
    "settings.voice_reply, Heart",
  ]);
  expect(view.queryByText(/speed/i)).toBeNull();
});

it("keeps the on-device voice on this phone", async () => {
  const view = await render(<VoiceSettingsScreen />);
  await waitFor(() => expect(getTtsModel).toHaveBeenCalled());

  await act(async () => {
    fireEvent.press(view.getByRole("switch", { name: "settings.voice_on_device" }));
  });
  expect(mockSetTtsModel).toHaveBeenCalledWith("device");
  expect(mockUpdateUser).not.toHaveBeenCalled();
});

it("lists only the reply voices of the app language's model and saves the one picked", async () => {
  const view = await render(<VoiceSettingsScreen />);
  expect(view.getByLabelText("settings.voice_reply, Heart")).toBeTruthy();
  await fireEvent.press(view.getByText("settings.voice_reply"));
  // English replies play in Kokoro's voices: none of Gemini's are offered.
  expect(view.queryByLabelText("Charon")).toBeNull();
  await fireEvent.press(view.getByLabelText("George"));
  await waitFor(() => expect(mockUpdateUser).toHaveBeenCalledWith({ reply_voice: "bm_george" }));
});

it("offers Gemini's voices where it reads replies", async () => {
  mockLocale = "ru";
  mockReplyVoice = "kore";
  mockReplyHeard = "kore";
  const view = await render(<VoiceSettingsScreen />);
  expect(view.getByLabelText("settings.voice_reply, Kore")).toBeTruthy();
  await fireEvent.press(view.getByText("settings.voice_reply"));
  await fireEvent.press(view.getByLabelText("Orus"));
  await waitFor(() => expect(mockUpdateUser).toHaveBeenCalledWith({ reply_voice: "orus" }));
});

it("never picked: the voice heard is ticked and named", async () => {
  // Never picked: the row names the voice heard (Heart, the first) and the menu ticks it.
  const view = await render(<VoiceSettingsScreen />);
  expect(view.getByLabelText("settings.voice_reply, Heart")).toBeTruthy();
  await fireEvent.press(view.getByText("settings.voice_reply"));
  expect(view.queryByLabelText("settings.voice_reply_follow")).toBeNull();
  await fireEvent.press(view.getByLabelText("George"));
  await waitFor(() => expect(mockUpdateUser).toHaveBeenCalledWith({ reply_voice: "bm_george" }));
});

it("says the voice picked, in the engine that plays it", async () => {
  const view = await render(<VoiceSettingsScreen />);
  await fireEvent.press(view.getByText("settings.voice_reply"));
  await fireEvent.press(view.getByLabelText("George"));
  await waitFor(() => expect(mockPreviewVoice).toHaveBeenCalledWith("tok", "bm_george", "en"));
});

// On Free a pick of a paid voice was saved, its preview stayed silent, and nothing said why:
// the pick now saves nothing and opens the plans page.
describe("on a plan without the paid voices", () => {
  beforeEach(() => {
    mockFeatures = ["image_generation"];
  });

  it("opens the plans page for a reply voice, and saves none", async () => {
    const view = await render(<VoiceSettingsScreen />);
    await fireEvent.press(view.getByText("settings.voice_reply"));
    await fireEvent.press(view.getByLabelText("George"));
    expect(view.getByTestId("plans-page")).toBeTruthy();
    expect(mockUpdateUser).not.toHaveBeenCalled();
    expect(mockPreviewVoice).not.toHaveBeenCalled();
  });

  it("lets the phone's own voice on, and opens the plans page to turn it off again", async () => {
    const view = await render(<VoiceSettingsScreen />);
    await waitFor(() => expect(getTtsModel).toHaveBeenCalled());
    const phoneVoice = () => view.getByRole("switch", { name: "settings.voice_on_device" });
    // On: the phone's own voice is every plan's.
    await act(async () => {
      fireEvent.press(phoneVoice());
    });
    expect(view.queryByTestId("plans-page")).toBeNull();
    expect(mockSetTtsModel).toHaveBeenCalledTimes(1);
    expect(phoneVoice().props.accessibilityState.checked).toBe(true);
    // Off asks for the natural voice, a paid plan's: the switch stays on.
    await act(async () => {
      fireEvent.press(phoneVoice());
    });
    expect(view.getByTestId("plans-page")).toBeTruthy();
    expect(mockSetTtsModel).toHaveBeenCalledTimes(1);
    expect(phoneVoice().props.accessibilityState.checked).toBe(true);
  });
});

it("ticks the voice heard when the pick is from another app language", async () => {
  // George was picked in English; the app is in Russian now, where Gemini reads it as Puck.
  mockLocale = "ru";
  mockReplyVoice = "bm_george";
  mockReplyHeard = "puck";
  const view = await render(<VoiceSettingsScreen />);
  expect(view.getByLabelText("settings.voice_reply, Puck")).toBeTruthy();
  await fireEvent.press(view.getByText("settings.voice_reply"));
  expect(view.getByRole("radio", { name: "Puck" }).props.accessibilityState.checked).toBe(true);
});
