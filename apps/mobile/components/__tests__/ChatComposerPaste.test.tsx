/**
 * A long paste becomes the composer's attachment, a paste past the limit adds nothing, and a
 * draft longer than a message holds Send back with a note (features/chat/hooks/useComposerPaste.ts,
 * features/chat/model/messageLimit.ts).
 */
import { act, fireEvent, render } from "@testing-library/react-native";

import { ChatComposer } from "@/features/chat/components/ChatComposer";
import { PASTE_ATTACH_MIN_CHARS } from "@/features/chat/model/composerPaste";
import { mathKeyboardRequests } from "@/features/chat/model/mathKeyboardRequest";
import { MESSAGE_MAX_CHARS } from "@/features/chat/model/messageLimit";

import { DraftHarness } from "./DraftHarness";

const mockError = jest.fn();
jest.mock("@/contexts/actionFeedbackCore", () => ({ useActionFeedbackOptional: () => ({ error: mockError }) }));
jest.mock("expo-linear-gradient", () => {
  const { View } = jest.requireActual("react-native") as typeof import("react-native");
  return { LinearGradient: View };
});
jest.mock("@/contexts/AuthContext", () => ({ useAuthToken: () => "t" }));
jest.mock("@/features/speech/components/VoiceComposerWaveform", () => ({ VoiceComposerWaveform: () => null }));
jest.mock("@/features/speech/components/VoiceMicButton", () => ({ VoiceMicButton: () => null }));
jest.mock("@/features/speech/components/LiveTalkButton", () => ({ LiveTalkButton: () => null }));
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
};

beforeEach(() => jest.clearAllMocks());

describe("pasting into the composer", () => {
  it("hands a long paste over as a file and keeps the draft in the field", async () => {
    const onPasteAsFile = jest.fn(() => true);
    const pasted = "p".repeat(PASTE_ATTACH_MIN_CHARS + 1);
    const { getByTestId } = await render(
      <DraftHarness input="Summarize: ">
        <ChatComposer {...baseProps} onPasteAsFile={onPasteAsFile} />
      </DraftHarness>,
    );
    await fireEvent.changeText(getByTestId("chat-composer-input"), `Summarize: ${pasted}`);
    expect(onPasteAsFile).toHaveBeenCalledWith(pasted);
    expect(getByTestId("chat-composer-input").props.value).toBe("Summarize: ");
  });

  it("types a short paste in as text", async () => {
    const onPasteAsFile = jest.fn(() => true);
    const pasted = "p".repeat(PASTE_ATTACH_MIN_CHARS);
    const { getByTestId } = await render(
      <DraftHarness input="">
        <ChatComposer {...baseProps} onPasteAsFile={onPasteAsFile} />
      </DraftHarness>,
    );
    await fireEvent.changeText(getByTestId("chat-composer-input"), pasted);
    expect(onPasteAsFile).not.toHaveBeenCalled();
    expect(getByTestId("chat-composer-input").props.value).toBe(pasted);
  });

  it("adds nothing from a paste past the limit and says why", async () => {
    const onPasteAsFile = jest.fn(() => true);
    const { getByTestId } = await render(
      <DraftHarness input="draft">
        <ChatComposer {...baseProps} onPasteAsFile={onPasteAsFile} />
      </DraftHarness>,
    );
    await fireEvent.changeText(getByTestId("chat-composer-input"), `draft${"x".repeat(200_001)}`);
    expect(onPasteAsFile).not.toHaveBeenCalled();
    expect(mockError).toHaveBeenCalledWith("chat.paste_too_long");
    expect(getByTestId("chat-composer-input").props.value).toBe("draft");
  });

  // Review of 2026-12-20: with an attachment held, a long paste stays text, so a 200,000-
  // character paste filled the field with a draft Send would never take.
  it.each([
    ["an attachment is held", { pendingAttachment: { uri: "file:///photo.jpg" } as never }],
    ["the file could not be made", { onPasteAsFile: jest.fn(() => false) }],
  ])("adds nothing from a paste too long to send when %s, and says why", async (_label, props) => {
    const { getByTestId } = await render(
      <DraftHarness input="draft">
        <ChatComposer {...baseProps} {...props} />
      </DraftHarness>,
    );
    await fireEvent.changeText(getByTestId("chat-composer-input"), `draft${"x".repeat(MESSAGE_MAX_CHARS)}`);
    expect(mockError).toHaveBeenCalledWith("chat.message_too_long");
    expect(getByTestId("chat-composer-input").props.value).toBe("draft");
  });

  it("still types in a long paste that fits a message while an attachment is held", async () => {
    const pasted = "p".repeat(PASTE_ATTACH_MIN_CHARS + 1);
    const { getByTestId } = await render(
      <DraftHarness input="">
        <ChatComposer {...baseProps} pendingAttachment={{ uri: "file:///photo.jpg" } as never} />
      </DraftHarness>,
    );
    await fireEvent.changeText(getByTestId("chat-composer-input"), pasted);
    expect(mockError).not.toHaveBeenCalled();
    expect(getByTestId("chat-composer-input").props.value).toBe(pasted);
  });
});

describe("a draft longer than a message", () => {
  it("says so under the field and holds Send back", async () => {
    const onSend = jest.fn();
    const { getByLabelText, getByTestId } = await render(
      <DraftHarness input={"a".repeat(MESSAGE_MAX_CHARS + 1)}>
        <ChatComposer {...baseProps} onSend={onSend} />
      </DraftHarness>,
    );
    expect(getByTestId("composer-too-long").props.children).toBe("chat.message_too_long");
    const send = getByLabelText("chat.send_a11y");
    expect(send.props.accessibilityState).toMatchObject({ disabled: true });
    await fireEvent.press(send);
    expect(onSend).not.toHaveBeenCalled();
  });

  it("shows no note and sends at the limit", async () => {
    const onSend = jest.fn();
    const { getByLabelText, queryByTestId } = await render(
      <DraftHarness input={"a".repeat(MESSAGE_MAX_CHARS)}>
        <ChatComposer {...baseProps} onSend={onSend} />
      </DraftHarness>,
    );
    expect(queryByTestId("composer-too-long")).toBeNull();
    await fireEvent.press(getByLabelText("chat.send_a11y"));
    expect(onSend).toHaveBeenCalledTimes(1);
  });
});

describe("the maths pad's Paste key", () => {
  // Review of #3154: the pad's Paste was measured as the whole draft plus the clipboard, so
  // with an attachment held, pasting over a selected long draft was refused though the
  // draft it makes (the selection replaced) fits a message.
  it("measures a pad paste over a selection by the draft it makes, with an attachment held", async () => {
    const Clipboard = jest.requireMock("expo-clipboard") as { getStringAsync: jest.Mock };
    const pasted = "Summarize this chapter for me please. ".repeat(80).trim();
    Clipboard.getStringAsync.mockResolvedValueOnce(pasted);
    const draft = "d".repeat(MESSAGE_MAX_CHARS - 1_000);
    const { getByLabelText, getByTestId } = await render(
      <DraftHarness input={draft}>
        <ChatComposer {...baseProps} pendingAttachment={{ uri: "file:///photo.jpg" } as never} />
      </DraftHarness>,
    );
    await fireEvent(getByTestId("chat-composer-input"), "selectionChange", {
      nativeEvent: { selection: { start: 0, end: draft.length } },
    });
    await act(async () => mathKeyboardRequests.emit());
    await fireEvent.press(getByLabelText("chat.math_keyboard_paste"));
    await act(async () => {});
    expect(mockError).not.toHaveBeenCalled();
    expect(getByTestId("chat-composer-input").props.value).toBe(pasted);
  });

  it("hands a long clipboard over as a file, as the field does", async () => {
    const Clipboard = jest.requireMock("expo-clipboard") as { getStringAsync: jest.Mock };
    const pasted = "p".repeat(PASTE_ATTACH_MIN_CHARS + 1);
    Clipboard.getStringAsync.mockResolvedValueOnce(pasted);
    const onPasteAsFile = jest.fn(() => true);
    const { getByLabelText, getByTestId } = await render(
      <DraftHarness input="">
        <ChatComposer {...baseProps} onPasteAsFile={onPasteAsFile} />
      </DraftHarness>,
    );
    await act(async () => mathKeyboardRequests.emit());
    await fireEvent.press(getByLabelText("chat.math_keyboard_paste"));
    await act(async () => {});
    expect(onPasteAsFile).toHaveBeenCalledWith(pasted);
    expect(getByTestId("chat-composer-input").props.value).toBe("");
  });
});
