import { act, fireEvent, render, waitFor } from "@testing-library/react-native";

import { VoiceSettingsRow } from "@/features/account/components/VoiceSettingsRow";

const mockUpdateUser = jest.fn();
let mockReplyVoice: string | null = null;
let mockReplyHeard = "af_heart";
let mockLocale = "en";
let mockFeatures = ["speech_tts", "live_talk"];
const mockPreviewVoice = jest.fn();
const mockDropPreview = jest.fn();

function mockUser() {
  return {
    reply_voice: mockReplyVoice,
    reply_voice_heard: mockReplyHeard,
    locale: mockLocale,
    features: mockFeatures,
  };
}

let mockBlur: (() => void) | void;
jest.mock("expo-router", () => ({
  Redirect: () => null,
  useFocusEffect: (effect: () => (() => void) | void) => { mockBlur = effect(); },
  router: { push: jest.fn() },
}));
jest.mock("@/contexts/AuthContext", () => ({
  useAuth: () => ({ token: "tok", user: mockUser(), updateUser: mockUpdateUser }),
  useAuthUserReader: () => () => mockUser(),
}));
jest.mock("@/features/speech/model/voicePreview", () => ({
  previewVoice: (...args: unknown[]) => mockPreviewVoice(...args),
  dropPendingPreview: () => mockDropPreview(),
}));
jest.mock("@/contexts/actionFeedbackCore", () => ({ useActionFeedbackOptional: () => null }));
jest.mock("@/features/billing/components/UpgradeSheet", () => {
  const { Text } = jest.requireActual("react-native") as typeof import("react-native");
  return {
    UpgradeSheet: ({ visible, source }: { visible: boolean; source?: string }) =>
      visible ? <Text testID="plans-page">{source}</Text> : null,
  };
});
beforeEach(() => {
  jest.clearAllMocks();
  mockReplyVoice = null;
  mockReplyHeard = "af_heart";
  mockLocale = "en";
  mockFeatures = ["speech_tts", "live_talk"];
  mockUpdateUser.mockResolvedValue(undefined);
});

// The owner, 2026-12-06: no speed (read-aloud plays at 1×). One voice for Listen and live talk.
it("is one row, with no speed and no switch for the phone's own voice", async () => {
  const view = await render(<VoiceSettingsRow />);
  expect(view.getAllByLabelText(/^settings\.voice\w*, /).map((row) => row.props.accessibilityLabel)).toEqual([
    "settings.voice, Heart",
  ]);
  expect(view.queryByText(/speed/i)).toBeNull();
  expect(view.queryByRole("switch")).toBeNull();
});

it("lists only the reply voices of the app language's model and saves the one picked", async () => {
  const view = await render(<VoiceSettingsRow />);
  expect(view.getByLabelText("settings.voice, Heart")).toBeTruthy();
  await fireEvent.press(view.getByText("settings.voice"));
  // English replies play in Kokoro's voices: none of Gemini's are offered.
  expect(view.queryByLabelText("Charon")).toBeNull();
  await fireEvent.press(view.getByLabelText("George"));
  await waitFor(() => expect(mockUpdateUser).toHaveBeenCalledWith({ reply_voice: "bm_george" }));
});

it("offers Gemini's voices where it reads replies", async () => {
  mockLocale = "ru";
  mockReplyVoice = "kore";
  mockReplyHeard = "kore";
  const view = await render(<VoiceSettingsRow />);
  expect(view.getByLabelText("settings.voice, Kore")).toBeTruthy();
  await fireEvent.press(view.getByText("settings.voice"));
  await fireEvent.press(view.getByLabelText("Orus"));
  await waitFor(() => expect(mockUpdateUser).toHaveBeenCalledWith({ reply_voice: "orus" }));
});

it("never picked: the voice heard is ticked and named", async () => {
  // Never picked: the row names the voice heard (Heart, the first) and the menu ticks it.
  const view = await render(<VoiceSettingsRow />);
  expect(view.getByLabelText("settings.voice, Heart")).toBeTruthy();
  await fireEvent.press(view.getByText("settings.voice"));
  expect(view.getByRole("radio", { name: "Heart" }).props.accessibilityState.checked).toBe(true);
  await fireEvent.press(view.getByLabelText("George"));
  await waitFor(() => expect(mockUpdateUser).toHaveBeenCalledWith({ reply_voice: "bm_george" }));
});

it("says the voice picked, in the engine that plays it", async () => {
  const view = await render(<VoiceSettingsRow />);
  await fireEvent.press(view.getByText("settings.voice"));
  await fireEvent.press(view.getByLabelText("George"));
  await waitFor(() => expect(mockPreviewVoice).toHaveBeenCalledWith("tok", "bm_george", "en"));
});

// Review of #3260: the greeting came after the page was left, over a reply being read aloud.
it("says nothing once Settings is left, a slow save or not", async () => {
  let saved = () => {};
  mockUpdateUser.mockReturnValue(new Promise<void>((resolve) => { saved = resolve; }));
  const view = await render(<VoiceSettingsRow />);
  await fireEvent.press(view.getByText("settings.voice"));
  await fireEvent.press(view.getByLabelText("George"));
  await view.unmount();
  expect(mockDropPreview).toHaveBeenCalled();
  await act(async () => { saved(); });
  expect(mockPreviewVoice).not.toHaveBeenCalled();
});

// Two languages that share their voices: the server still had Russian when Turkish was shown.
it("says nothing once the language changed, the same voice in it or not", async () => {
  mockLocale = "ru";
  mockReplyHeard = "puck";
  let saved = () => {};
  mockUpdateUser.mockReturnValue(new Promise<void>((resolve) => { saved = resolve; }));
  const view = await render(<VoiceSettingsRow />);
  await fireEvent.press(view.getByText("settings.voice"));
  await fireEvent.press(view.getByLabelText("Orus"));
  mockLocale = "tr";
  await view.rerender(<VoiceSettingsRow />);
  await act(async () => { saved(); });
  expect(mockPreviewVoice).not.toHaveBeenCalled();
});

// Review of #3260: George, picked in English, spoke after the app was switched to Russian.
it("says nothing in a voice of the language just left", async () => {
  let saved = () => {};
  mockUpdateUser.mockReturnValue(new Promise<void>((resolve) => { saved = resolve; }));
  const view = await render(<VoiceSettingsRow />);
  await fireEvent.press(view.getByText("settings.voice"));
  await fireEvent.press(view.getByLabelText("George"));
  mockDropPreview.mockClear();
  mockLocale = "ru";
  await view.rerender(<VoiceSettingsRow />);
  // The server's word on the voice heard is still the English one: none is named.
  expect(view.queryByLabelText("settings.voice, George")).toBeNull();
  expect(view.getByLabelText("settings.voice")).toBeTruthy();
  expect(mockDropPreview).toHaveBeenCalledTimes(1);
  await act(async () => { saved(); });
  expect(mockPreviewVoice).not.toHaveBeenCalled();
});

// On Free a pick of a paid voice was saved, its preview stayed silent, and nothing said why:
// the pick now saves nothing and opens the plans page.
describe("on a plan without the paid voices", () => {
  beforeEach(() => {
    mockFeatures = ["image_generation"];
  });

  // Free hears the phone's own voice: naming Heart here said otherwise.
  it("says Pro in place of a voice it does not play", async () => {
    const view = await render(<VoiceSettingsRow />);
    expect(view.getByLabelText("settings.voice, plans.pro")).toBeTruthy();
    await fireEvent.press(view.getByText("settings.voice"));
    expect(view.getByRole("radio", { name: "Heart" }).props.accessibilityState.checked).toBe(false);
  });

  it("opens the plans page for a reply voice, and saves none", async () => {
    const view = await render(<VoiceSettingsRow />);
    await fireEvent.press(view.getByText("settings.voice"));
    await fireEvent.press(view.getByLabelText("George"));
    expect(view.getByTestId("plans-page")).toBeTruthy();
    expect(mockUpdateUser).not.toHaveBeenCalled();
    expect(mockPreviewVoice).not.toHaveBeenCalled();
  });

});

it("ticks the voice heard when the pick is from another app language", async () => {
  // George was picked in English; the app is in Russian now, where Gemini reads it as Puck.
  mockLocale = "ru";
  mockReplyVoice = "bm_george";
  mockReplyHeard = "puck";
  const view = await render(<VoiceSettingsRow />);
  expect(view.getByLabelText("settings.voice, Puck")).toBeTruthy();
  await fireEvent.press(view.getByText("settings.voice"));
  expect(view.getByRole("radio", { name: "Puck" }).props.accessibilityState.checked).toBe(true);
});

// Review of #3260: George's clip, still on its way, spoke while the row already said Bella.
it("silences the last pick as soon as another voice is picked", async () => {
  const view = await render(<VoiceSettingsRow />);
  await fireEvent.press(view.getByText("settings.voice"));
  await fireEvent.press(view.getByLabelText("George"));
  await waitFor(() => expect(mockPreviewVoice).toHaveBeenCalledWith("tok", "bm_george", "en"));
  mockDropPreview.mockClear();
  mockUpdateUser.mockReturnValue(new Promise<void>(() => {}));
  await fireEvent.press(view.getByText("settings.voice"));
  await fireEvent.press(view.getByLabelText("Bella"));
  expect(mockDropPreview).toHaveBeenCalledTimes(1);
  expect(mockPreviewVoice).toHaveBeenCalledTimes(1);
});

// Review of #3260: Preferences opened over Settings leaves it mounted, and the greeting still came.
it("says nothing once another page is opened over Settings", async () => {
  let saved = () => {};
  mockUpdateUser.mockReturnValue(new Promise<void>((resolve) => { saved = resolve; }));
  const view = await render(<VoiceSettingsRow />);
  await fireEvent.press(view.getByText("settings.voice"));
  await fireEvent.press(view.getByLabelText("George"));
  await act(async () => { mockBlur?.(); });
  await act(async () => { saved(); });
  expect(mockPreviewVoice).not.toHaveBeenCalled();
});
