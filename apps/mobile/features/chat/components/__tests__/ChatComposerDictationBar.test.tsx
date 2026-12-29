import { StyleSheet } from "react-native";
import { fireEvent, render } from "@testing-library/react-native";

import { ChatComposer } from "@/features/chat/components/ChatComposer";
import { COMPOSER_CONTROL_SIZE } from "@/features/chat/model/composerLogic";
import { AA, contrastRatio, SCHEME_ACCENTS } from "@/lib/__tests__/support/contrast";
import { lightTheme, themeFor } from "@/lib/theme/colors";
import { Space } from "@/lib/theme/space";
import { DraftHarness } from "@/components/__tests__/DraftHarness";

// The bar while dictating (owner, 2026-12-05): "the send icon on the right side, and the x
// (cancel) must have background". X in a filled well, the wave, then the composer's own Send
// where Send always sits.

jest.mock("@/features/chat/model/firstRun", () => ({ useFirstRun: () => false }));
jest.mock("@/lib/api", () => ({ api: { calculate: jest.fn(async () => ({ kind: null, latex: "" })) } }));
jest.mock("expo-linear-gradient", () => {
  const { View: MockView } = jest.requireActual("react-native") as typeof import("react-native");
  return { LinearGradient: MockView };
});
jest.mock("@/contexts/AuthContext", () => ({ useAuthToken: () => "t" }));
jest.mock("@/features/speech/components/VoiceComposerWaveform", () => {
  const { View: MockView } = jest.requireActual("react-native") as typeof import("react-native");
  return { VoiceComposerWaveform: () => <MockView testID="voice-waveform" /> };
});
jest.mock("@/features/speech/components/VoiceMicButton", () => {
  const { View: MockView } = jest.requireActual("react-native") as typeof import("react-native");
  return { VoiceMicButton: () => <MockView testID="voice-mic-button" /> };
});
jest.mock("@/features/attachments/components/ComposerAttachmentPreview", () => ({
  ComposerAttachmentPreview: () => null,
}));

const baseProps = {
  visible: true,
  streaming: false,
  pendingAttachment: null,
  onRemoveAttachment: jest.fn(),
  onCloseAttachSheet: jest.fn(),
  onPickAttachment: jest.fn(),
  onSend: jest.fn(),
  onStop: jest.fn(),
  isOffline: false,
  voiceAvailable: true,
  onVoicePress: jest.fn(),
};

type Take = { recording?: boolean; transcribing?: boolean; sending?: boolean; input?: string; quotaBlocked?: boolean };

function renderBar({ recording = true, transcribing = false, sending = false, input = "", quotaBlocked = false }: Take = {}) {
  const onSendVoice = jest.fn();
  const onCancelVoice = jest.fn();
  const screen = render(
    <DraftHarness input={input}>
      <ChatComposer
        {...baseProps}
        quotaBlocked={quotaBlocked}
        voiceRecording={recording}
        voiceTranscribing={transcribing}
        voiceSending={sending}
        onSendVoice={onSendVoice}
        onCancelVoice={onCancelVoice}
      />
    </DraftHarness>,
  );
  return { screen, onSendVoice, onCancelVoice };
}

const childIds = (node: { children: (string | { props: { testID?: string } })[] }) =>
  node.children.map((child) => (typeof child === "string" ? null : child.props.testID));

beforeEach(() => jest.clearAllMocks());

it("lays the bar out X, wave, Send, with neither the mic nor a stop", async () => {
  const view = await renderBar().screen;
  expect(childIds(view.getByTestId("composer-input-row"))).toEqual([
    "composer-attachment-button",
    "voice-waveform",
    "composer-trailing-controls",
  ]);
  const trailing = view.getByTestId("composer-trailing-controls");
  const slot = trailing.children[0] as { children: { props: { testID?: string } }[] };
  // Send alone in the trailing slot, its last place: where Send sits for a typed draft.
  expect(slot.children.map((child) => child.props.testID)).toEqual(["composer-send"]);
  expect(view.queryByTestId("voice-mic-button")).toBeNull();
});

it("puts Send in the same place before, during and after the take", async () => {
  const sendPlace = async (take: Take) => {
    const view = await renderBar(take).screen;
    const row = view.getByTestId("composer-input-row");
    const ids = childIds(row);
    const place = { index: ids.indexOf("composer-trailing-controls"), of: ids.length };
    expect(view.getByTestId("composer-send")).toBeTruthy();
    await view.unmount();
    return place;
  };
  const typed = await sendPlace({ recording: false, input: "Hello" });
  expect(await sendPlace({ recording: true })).toEqual(typed);
  expect(await sendPlace({ recording: false, transcribing: true })).toEqual(typed);
});

it("is the composer's own Send: its icon, size and accent fill, read as Send", async () => {
  const { screen, onSendVoice } = renderBar();
  const view = await screen;
  const send = view.getByTestId("composer-send");
  expect(send.props.accessibilityLabel).toBe("chat.send_a11y");
  expect(StyleSheet.flatten(send.props.style)).toMatchObject({
    width: COMPOSER_CONTROL_SIZE,
    height: COMPOSER_CONTROL_SIZE,
    backgroundColor: lightTheme.primary,
  });
  fireEvent.press(send);
  expect(onSendVoice).toHaveBeenCalledTimes(1);
  expect(baseProps.onSend).not.toHaveBeenCalled();
});

it("shows Send busy while a sent take's words land, and a tap then does nothing", async () => {
  const { screen, onSendVoice } = renderBar({ recording: false, transcribing: true, sending: true });
  const view = await screen;
  const send = view.getByTestId("composer-send");
  expect(send.props.accessibilityState).toEqual({ disabled: true, busy: true });
  fireEvent.press(send);
  expect(onSendVoice).not.toHaveBeenCalled();
});

// The time limit ended the take: its words land in the draft unsent, so Send only waits.
it("keeps Send waiting, not sending, while a take nobody sent lands", async () => {
  const { screen, onSendVoice } = renderBar({ recording: false, transcribing: true });
  const view = await screen;
  const send = view.getByTestId("composer-send");
  expect(send.props.accessibilityState).toEqual({ disabled: true, busy: false });
  fireEvent.press(send);
  expect(onSendVoice).not.toHaveBeenCalled();
});

// The day's limit: Send still ends the take, so the words reach the draft; the send itself
// is refused there, as a typed one is, with the banner saying why.
it("still ends the take when the day's messages are used up", async () => {
  const { screen, onSendVoice } = renderBar({ quotaBlocked: true });
  fireEvent.press((await screen).getByTestId("composer-send"));
  expect(onSendVoice).toHaveBeenCalledTimes(1);
});

it.each([
  [true, false],
  [false, true],
])("draws Cancel in a filled well the size of Send (recording %p, transcribing %p)", async (recording, transcribing) => {
  const { screen, onCancelVoice } = renderBar({ recording, transcribing });
  const view = await screen;
  const cancel = view.getByLabelText("chat.voice_cancel_a11y");
  expect(cancel.props.accessibilityRole).toBe("button");
  expect(StyleSheet.flatten(cancel.props.style)).toMatchObject({
    width: COMPOSER_CONTROL_SIZE,
    height: COMPOSER_CONTROL_SIZE,
    borderRadius: COMPOSER_CONTROL_SIZE / 2,
    backgroundColor: lightTheme.composerWell,
  });
  // A 44 pt target around the 36 pt well.
  expect(COMPOSER_CONTROL_SIZE + 2 * cancel.props.hitSlop).toBeGreaterThanOrEqual(Space.minTouch);
  expect(view.queryByTestId("composer-attachment-add-icon")).toBeNull();
  fireEvent.press(cancel);
  expect(onCancelVoice).toHaveBeenCalledTimes(1);
  expect(baseProps.onPickAttachment).not.toHaveBeenCalled();
});

// The X's mark against its well, and the well against the pill, in both schemes and every
// accent (the well is neutral, so no accent can lose it).
it.each(SCHEME_ACCENTS)("keeps Cancel readable on its well (%s, %s)", (scheme, accent) => {
  const theme = themeFor(scheme, accent);
  expect(contrastRatio(theme.text, theme.composerWell)).toBeGreaterThanOrEqual(AA);
  expect(contrastRatio(theme.composerWell, theme.composerBg)).toBeGreaterThan(1.1);
  // Send's arrow on its accent fill, beside it.
  expect(contrastRatio(theme.onPrimary, theme.primary)).toBeGreaterThanOrEqual(3);
});
