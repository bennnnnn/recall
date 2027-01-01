import { Dimensions, Platform, ScrollView, StyleSheet, TextInput, View } from "react-native";
import { act, fireEvent, render, waitFor, within } from "@testing-library/react-native";

import { mathKeyboardRequests } from "@/features/chat/model/mathKeyboardRequest";
import { ChatComposer, COMPOSER_HEIGHT } from "@/features/chat/components/ChatComposer";
import { api } from "@/lib/api";
import { PAD_DRAFT_SIZE } from "@/features/chat/components/mathDraftSize";
import { MATH_LIVE_ANSWER_HEIGHT } from "@/features/chat/components/MathLiveAnswer";
import { KEY_HEIGHT_MIN, mathPadHeight, converterKeyHeight, padKeyHeight } from "@/lib/math/keyboard/pad";
import { darkTheme, lightTheme } from "@/lib/theme/colors";
import { ACCENTS } from "@/lib/theme/accent";
import { ComposerDraftProvider, useComposerDraftApi } from "@/features/chat/context/ComposerDraftContext";
import { homeOnScreen } from "@/features/home/model/homeOnScreen";

import { DraftHarness } from "./DraftHarness";

/** The math preview is hidden from screen readers (the text field reads the draft); look inside it. */
const HIDDEN_TOO = { includeHiddenElements: true };


/** The + sheet's "Math keyboard" row: the composer opens its pad. */
const openMathKeyboard = () =>
  act(async () => {
    mathKeyboardRequests.emit();
  });

/** Set by a test to draw the composer in one scheme; null leaves the real one. */
let mockScheme: "light" | "dark" | null = null;
jest.mock("@/features/chat/model/firstRun", () => ({ useFirstRun: () => false }));
jest.mock("@/lib/api", () => ({ api: { calculate: jest.fn(async () => ({ kind: null, latex: "" })) } }));
jest.mock("@/lib/theme/colorScheme", () => {
  const actual = jest.requireActual("@/lib/theme/colorScheme");
  return { ...actual, useResolvedColorScheme: () => mockScheme ?? actual.useResolvedColorScheme() };
});
jest.mock("expo-linear-gradient", () => {
  const { View } = jest.requireActual("react-native") as typeof import("react-native");
  return { LinearGradient: View };
});

jest.mock("@/contexts/AuthContext", () => ({
  useAuthToken: () => "t",
}));

jest.mock("@/features/speech/components/VoiceComposerWaveform", () => ({
  VoiceComposerWaveform: () => null,
}));

jest.mock("@/features/speech/components/VoiceMicButton", () => {
  const { View } = jest.requireActual("react-native") as typeof import("react-native");
  return {
    VoiceMicButton: ({ hitSlop }: { hitSlop: import("react-native").Insets }) => <View testID="voice-mic-button" hitSlop={hitSlop} />,
  };
});

jest.mock("@/features/attachments/components/ComposerAttachmentPreview", () => ({
  ComposerAttachmentPreview: () => {
    const { View: RNView } = jest.requireActual("react-native");
    return <RNView testID="attachment-preview" />;
  },
}));

// The RN jest preset reports a 2x text size. Sizes here are at the default
// unless a test raises it; the preset's other window metrics stay.
const presetDimensionsGet = Dimensions.get.bind(Dimensions);
let windowFontScale = 1;
jest
  .spyOn(Dimensions, "get")
  .mockImplementation((dim) => ({ ...presetDimensionsGet(dim), fontScale: windowFontScale }));
beforeEach(() => {
  windowFontScale = 1;
});

/** What the converter's Send passes: the draft stays, and a retry checks the conversion is unchanged. */
const asConversion = { leaveComposer: true, stillAsked: expect.any(Function) };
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

describe("ChatComposer math keyboard", () => {
  beforeEach(() => {
    jest.clearAllMocks();
  });

  it.each([
    "What is sqrt{81}?",
    "Let x=-5. Evaluate x^2",
    "Use $x^2$ with a $5 example",
  ])("keeps ordinary typing on the messaging keyboard with the native caret: %s", async (text) => {
    const { getByTestId, queryByTestId } = await render(
      <DraftHarness>
        <ChatComposer {...baseProps} />
      </DraftHarness>,
    );
    for (let i = 1; i <= text.length; i += 1) {
      const next = text.slice(0, i);
      await fireEvent.changeText(getByTestId("chat-composer-input"), next);
      const native = getByTestId("chat-composer-input");
      expect(native.props.value).toBe(next);
      expect(native.props.autoCorrect).toBe(true);
      expect(native.props.spellCheck).toBe(true);
      expect(native.props.autoCapitalize).toBe("sentences");
      expect(native.props.selection).toBeUndefined();
      expect(native.props.caretHidden).toBe(false);
      expect(native.props.pointerEvents).toBe("auto");
      expect(queryByTestId("math-draft-preview", HIDDEN_TOO)).toBeNull();
    }
  });

  it("uses messaging input until the math pad is open", async () => {
    const { getByTestId } = await render(<ChatComposer {...baseProps} />);
    const expectMessaging = () => {
      const native = getByTestId("chat-composer-input");
      expect(native.props.autoCorrect).toBe(true);
      expect(native.props.spellCheck).toBe(true);
      expect(native.props.autoCapitalize).toBe("sentences");
    };
    const expectMathEditor = () => {
      const native = getByTestId("chat-composer-input");
      expect(native.props.autoCorrect).toBe(false);
      expect(native.props.spellCheck).toBe(false);
      expect(native.props.autoCapitalize).toBe("none");
    };
    expectMessaging();
    await openMathKeyboard();
    expectMathEditor();
    await fireEvent.press(getByTestId("math-keyboard-back"));
    expectMessaging();
  });

  it("types on inside the maths when the pad opens on a draft closed after it", async () => {
    // The caret waited after the `$`, for words: "+5" there joined no sum and showed no answer.
    const { getByTestId, queryByTestId } = await render(
      <DraftHarness>
        <ChatComposer {...baseProps} />
      </DraftHarness>,
    );
    await openMathKeyboard();
    await fireEvent.press(getByTestId("math-key-digit-7"));
    await fireEvent.press(getByTestId("math-keyboard-back"));
    expect(queryByTestId("math-keyboard-back")).toBeNull();
    await openMathKeyboard();
    await fireEvent.press(getByTestId("math-key-plus"));
    await fireEvent.press(getByTestId("math-key-digit-5"));
    expect(getByTestId("chat-composer-input", HIDDEN_TOO).props.value).toBe("$7+5$");
  });

  it("asks the server about a draft with letters, unless the phone is offline", async () => {
    const calculate = jest.mocked(api.calculate);
    calculate.mockClear();
    const composer = (isOffline: boolean) => <DraftHarness><ChatComposer {...baseProps} isOffline={isOffline} /></DraftHarness>;
    const { getByTestId, rerender } = await render(composer(false));
    await fireEvent.changeText(getByTestId("chat-composer-input"), "$x+x$");
    await openMathKeyboard();
    await waitFor(() => expect(calculate).toHaveBeenCalledWith("t", "x+x", expect.anything()));
    await rerender(composer(true));
    await fireEvent.changeText(getByTestId("chat-composer-input"), "$y+y$");
    await act(async () => { await new Promise((done) => setTimeout(done, 500)); });
    expect(calculate).toHaveBeenCalledTimes(1);
  });

  it("folds back to the small composer when the pad goes down on an empty draft", async () => {
    const { getByTestId, queryByTestId } = await render(<ChatComposer {...baseProps} />);
    const surface = () => StyleSheet.flatten(getByTestId("composer-surface").props.style);
    expect(surface().flexGrow).toBeUndefined();
    await openMathKeyboard();
    expect(surface()).toMatchObject({ flexGrow: 1, flexShrink: 1 });
    await fireEvent.press(getByTestId("math-keyboard-back"));
    expect(surface().flexGrow).toBeUndefined();
    expect(queryByTestId("composer-expand")).toBeNull();
  });

  // Typing swaps the mic for Send in the same place: the scanner never moves under a finger.
  it("keeps the scanner first, before the mic and then before Send", async () => {
    const order = (view: { toJSON: () => unknown }) => {
      const tree = JSON.stringify(view.toJSON());
      return ["composer-scan", "voice-mic-button", "composer-send"]
        .filter((id) => tree.includes(`"${id}"`))
        .sort((x, y) => tree.indexOf(`"${x}"`) - tree.indexOf(`"${y}"`));
    };
    const view = await render(
      <DraftHarness>
        <ChatComposer {...baseProps} voiceAvailable onVoicePress={jest.fn()} onOpenMathScanner={jest.fn()} />
      </DraftHarness>,
    );
    expect(order(view)).toEqual(["composer-scan", "voice-mic-button"]);
    // The mic reaches no slop toward the scanner either.
    expect(view.getByTestId("voice-mic-button").props.hitSlop).toMatchObject({ left: 0 });
    await fireEvent.changeText(view.getByTestId("chat-composer-input"), "h");
    expect(order(view)).toEqual(["composer-scan", "composer-send"]);
    // Send reaches no slop toward the scanner: a tap on its edge never sends.
    expect(view.getByTestId("composer-send").props.hitSlop).toMatchObject({ left: 0 });
    // A stream puts Stop in Send's place: the scanner stays, and so does the row's width.
    await view.rerender(
      <DraftHarness>
        <ChatComposer {...baseProps} streaming voiceAvailable onVoicePress={jest.fn()} onOpenMathScanner={jest.fn()} />
      </DraftHarness>,
    );
    expect(view.getByTestId("composer-scan").props.accessibilityState).toMatchObject({ disabled: true });
    expect(view.getByLabelText("chat.stop_a11y").props.hitSlop).toMatchObject({ left: 0 });
  });

  // Sent, the draft clears while the send is still on its way: its busy Send keeps the mic's
  // place, so the row does not widen and move the scanner.
  it("shows the busy Send in the mic's place after the draft clears", async () => {
    const order = (view: { toJSON: () => unknown }) => {
      const tree = JSON.stringify(view.toJSON());
      return ["composer-scan", "voice-mic-button", "composer-send"].filter((id) => tree.includes(`"${id}"`));
    };
    const view = await render(
      <DraftHarness>
        <ChatComposer {...baseProps} sendBusy voiceAvailable onVoicePress={jest.fn()} onOpenMathScanner={jest.fn()} />
      </DraftHarness>,
    );
    expect(order(view)).toEqual(["composer-scan", "composer-send"]);
  });

  it("hides +, mic, the scanner and the placeholder beside the maths pad, and clears the draft at once", async () => {
    const { getByTestId, queryByTestId } = await render(
      <DraftHarness>
        <ChatComposer {...baseProps} voiceAvailable onVoicePress={jest.fn()} onOpenMathScanner={jest.fn()} />
      </DraftHarness>,
    );
    expect(getByTestId("composer-scan")).toBeTruthy();
    expect(getByTestId("voice-mic-button")).toBeTruthy();
    expect(getByTestId("chat-composer-placeholder", HIDDEN_TOO)).toBeTruthy();
    await openMathKeyboard();
    for (const id of ["chat-composer-placeholder", "composer-attachment-button", "voice-mic-button", "composer-scan"]) {
      expect(queryByTestId(id, HIDDEN_TOO)).toBeNull();
    }
    expect(queryByTestId("composer-math-clear")).toBeNull();
    // Its place is there before the first key, so typing never moves the draft.
    expect(getByTestId("composer-math-top-row")).toBeTruthy();
    await fireEvent.press(getByTestId("math-key-digit-3"));
    await fireEvent.press(getByTestId("math-key-digit-4"));
    expect(getByTestId("chat-composer-input").props.value).toContain("34");
    await fireEvent.press(getByTestId("composer-math-clear"));
    expect(getByTestId("chat-composer-input").props.value).toBe("");
    expect(queryByTestId("composer-math-clear")).toBeNull();
    expect(getByTestId("composer-math-top-row")).toBeTruthy();
  });

  it("does not enable preview just by opening and closing an empty math pad", async () => {
    const { getByTestId, queryByTestId } = await render(
      <DraftHarness>
        <ChatComposer {...baseProps} />
      </DraftHarness>,
    );
    await openMathKeyboard();
    await fireEvent.press(getByTestId("math-keyboard-back"));
    const text = "The price is $5.00";
    for (let i = 1; i <= text.length; i += 1) {
      await fireEvent.changeText(getByTestId("chat-composer-input"), text.slice(0, i));
      expect(getByTestId("chat-composer-input").props.selection).toBeUndefined();
      expect(queryByTestId("math-draft-preview", HIDDEN_TOO)).toBeNull();
    }
  });

  // With the pad down (the back arrow, Android Back), drawn maths took no tap: the field under them is parked.
  it.each(["chat-composer-field", "math-slot-after"])("reopens the math keyboard on a tap on drawn maths (%s)", async (target) => {
    const { getByTestId, queryByTestId } = await render(
      <DraftHarness>
        <ChatComposer {...baseProps} />
      </DraftHarness>,
    );
    await openMathKeyboard();
    await fireEvent.press(getByTestId("math-key-frac"));
    await fireEvent.press(getByTestId("math-keyboard-back"));
    expect(queryByTestId("math-keyboard-pad")).toBeNull();
    expect(getByTestId("math-draft-preview", HIDDEN_TOO)).toBeTruthy();
    await fireEvent.press(getByTestId(target, HIDDEN_TOO));
    expect(getByTestId("math-keyboard-pad")).toBeTruthy();
  });

  it("keeps a saved native draft literal after switching away from a math draft", async () => {
    let api: ReturnType<typeof useComposerDraftApi>;
    function ApiProbe() {
      api = useComposerDraftApi();
      return null;
    }
    const { getByTestId, queryByTestId } = await render(
      <ComposerDraftProvider>
        <ApiProbe />
        <ChatComposer {...baseProps} />
      </ComposerDraftProvider>,
    );
    await act(() => api.switchThread("literal"));
    await fireEvent.changeText(getByTestId("chat-composer-input"), "The price is $5");
    await act(() => api.switchThread("math"));
    await openMathKeyboard();
    await fireEvent.press(getByTestId("math-key-frac"));
    expect(getByTestId("math-draft-preview", HIDDEN_TOO)).toBeTruthy();
    await act(() => api.switchThread("literal"));
    expect(getByTestId("chat-composer-input").props.value).toBe("The price is $5");
    expect(getByTestId("chat-composer-input").props.selection).toBeUndefined();
    expect(queryByTestId("math-draft-preview", HIDDEN_TOO)).toBeNull();
    expect(queryByTestId("math-keyboard-pad")).toBeNull();
    await fireEvent.changeText(getByTestId("chat-composer-input"), "The price is $50");
    expect(getByTestId("chat-composer-input").props.value).toBe("The price is $50");
    expect(queryByTestId("math-draft-preview", HIDDEN_TOO)).toBeNull();
  });

  it("shows a guarded busy send control before streaming starts", async () => {
    const onSend = jest.fn();
    const { getByLabelText } = await render(
      <DraftHarness input="">
        <ChatComposer {...baseProps} sendBusy onSend={onSend} />
      </DraftHarness>,
    );

    const send = getByLabelText("chat.sending");
    expect(send.props.accessibilityState).toEqual({ disabled: true, busy: true });
    await fireEvent.press(send);
    expect(onSend).not.toHaveBeenCalled();
  });

  it("holds Send and shows the + busy while a picked photo is being prepared", async () => {
    const onSend = jest.fn();
    const { getByLabelText, getByTestId, rerender } = await render(
      <DraftHarness input="what is this?">
        <ChatComposer {...baseProps} attachPicking onSend={onSend} />
      </DraftHarness>,
    );
    const send = getByLabelText("chat.send_a11y");
    expect(send.props.accessibilityState).toEqual({ disabled: true, busy: false });
    await fireEvent.press(send);
    expect(onSend).not.toHaveBeenCalled();
    expect(getByTestId("composer-attachment-busy")).toBeTruthy();
    expect(getByTestId("composer-attachment-button").props.accessibilityState).toMatchObject({ busy: true });

    await rerender(
      <DraftHarness input="what is this?">
        <ChatComposer {...baseProps} onSend={onSend} />
      </DraftHarness>,
    );
    await fireEvent.press(getByLabelText("chat.send_a11y"));
    expect(onSend).toHaveBeenCalledTimes(1);
  });

  it("shows an immediate locating status without clearing the draft", async () => {
    const { getByTestId } = await render(
      <DraftHarness input="coffee near me">
        <ChatComposer
          {...baseProps}
          sendBusy
          sendStatus="chat.locating"
        />
      </DraftHarness>,
    );

    expect(getByTestId("chat-composer-input").props.value).toBe("coffee near me");
    expect(getByTestId("composer-send-status").props.children).toBe(
      "chat.locating",
    );
  });

  it("keeps reporting its size while the drawer hides it, so the chat under the drawer keeps its layout", async () => {
    const onInputFrameExtraChange = jest.fn();
    const onMathChromeHeightChange = jest.fn();
    const composer = (visible: boolean) => (
      <DraftHarness input={"First line\nSecond line"}>
        <ChatComposer
          {...baseProps}
          visible={visible}
          sendStatus="chat.locating"
          onInputFrameExtraChange={onInputFrameExtraChange}
          onMathChromeHeightChange={onMathChromeHeightChange}
        />
      </DraftHarness>
    );
    const view = await render(composer(true));
    const extra = onInputFrameExtraChange.mock.calls.at(-1)?.[0];
    const chrome = onMathChromeHeightChange.mock.calls.at(-1)?.[0];
    expect(extra).toBeGreaterThan(0);
    expect(chrome).toBeGreaterThan(0);
    // Review of #2334: the status line is chrome, but the pad is closed, so the attachment
    // menu (which rises by the second value) stays on the bottom edge.
    expect(onMathChromeHeightChange.mock.calls.at(-1)?.[1]).toBe(0);
    onInputFrameExtraChange.mockClear();
    onMathChromeHeightChange.mockClear();

    await view.rerender(composer(false));
    expect(view.queryByTestId("chat-composer")).toBeNull();
    expect(onInputFrameExtraChange).not.toHaveBeenCalled();
    expect(onMathChromeHeightChange).not.toHaveBeenCalled();
  });

  it("returns an expanded multiline input to its default height after send", async () => {
    function SendClearsDraft() {
      const draft = useComposerDraftApi();
      return <ChatComposer {...baseProps} onSend={() => draft.setInput("")} />;
    }

    const { getByTestId, getByLabelText } = await render(
      <DraftHarness input="A long message that wraps across several lines in the composer before it is sent.">
        <SendClearsDraft />
      </DraftHarness>,
    );
    const composerInput = getByTestId("chat-composer-input");

    await fireEvent(composerInput, "contentSizeChange", {
      nativeEvent: { contentSize: { width: 240, height: 112 } },
    });
    expect(getByTestId("chat-composer-input")).toHaveStyle({ height: 112, paddingTop: 0 });

    await fireEvent.press(getByLabelText("chat.send_a11y"));

    await waitFor(() => {
      expect(getByTestId("chat-composer-input").props.value).toBe("");
      expect(getByTestId("chat-composer-input")).toHaveStyle({ height: 24 });
    });
  });

  it("leaves the text field its own screen-reader element", async () => {
    // iOS reads an accessible view as one element and hides what is inside it: a text
    // field under one would be read as a role-less "Message" with no draft and no editing.
    const { getByTestId } = await render(
      <DraftHarness>
        <ChatComposer {...baseProps} />
      </DraftHarness>,
    );
    const input = getByTestId("chat-composer-input");
    const wrappers: string[] = [];
    for (let node = input.parent; node; node = node.parent) {
      if (node.props.accessible === true) wrappers.push(node.props.testID ?? String(node.type));
    }
    expect(wrappers).toEqual([]);
  });

  it("grows the field when a leading Return adds a line", async () => {

    const { getByTestId } = await render(
      <DraftHarness>
        <ChatComposer {...baseProps} />
      </DraftHarness>,
    );
    const composerInput = getByTestId("chat-composer-input");

    expect(composerInput.props.accessibilityLabel).toBe("chat.placeholder");
    expect(composerInput.props.maxFontSizeMultiplier).toBe(1.5);

    await fireEvent.changeText(composerInput, "\n");
    await fireEvent(composerInput, "contentSizeChange", {
      nativeEvent: { contentSize: { width: 240, height: 50 } },
    });

    expect(getByTestId("chat-composer-input").props.value).toBe("\n");
    expect(getByTestId("chat-composer-input")).toHaveStyle({ height: 48, paddingTop: 0 });
    // The field grows upward; the button row stays under it.
    expect(getByTestId("composer-input-row")).toHaveStyle({ alignItems: "flex-end" });
  });

  it("caps the placeholder at one line and hides it once there is a draft", async () => {
    const { getByTestId, queryByTestId } = await render(
      <DraftHarness>
        <ChatComposer {...baseProps} />
      </DraftHarness>,
    );
    // Hidden from screen readers: the field's own label reads it.
    const placeholder = getByTestId("chat-composer-placeholder", HIDDEN_TOO);
    expect(placeholder.props.numberOfLines).toBe(1);
    expect(placeholder.props.ellipsizeMode).toBe("tail");
    expect(placeholder).toHaveTextContent("chat.placeholder");
    // The native placeholder would wrap: the field draws none of its own.
    expect(getByTestId("chat-composer-input").props.placeholder).toBeUndefined();

    await fireEvent.changeText(getByTestId("chat-composer-input"), "Hi");
    expect(queryByTestId("chat-composer-placeholder", HIDDEN_TOO)).toBeNull();
  });

  it.each([
    ["light", lightTheme.placeholder],
    ["dark", darkTheme.placeholder],
  ] as const)("draws the placeholder in the %s placeholder token", async (scheme, color) => {
    mockScheme = scheme;
    try {
      const { getByTestId } = await render(
        <DraftHarness>
          <ChatComposer {...baseProps} />
        </DraftHarness>,
      );
      expect(getByTestId("chat-composer-placeholder", HIDDEN_TOO)).toHaveStyle({ color });
    } finally {
      mockScheme = null;
    }
  });

  it("asks on the home and replies in a chat, with no examples cycling", async () => {
    // Five examples cycled on the home, and on a narrow phone most were cut off ("Snap a
    // math proble…"): the home reads "Ask Recall" and a chat "Reply to Recall".
    jest.useFakeTimers();
    try {
      const { getByTestId } = await render(
        <DraftHarness>
          <ChatComposer {...baseProps} />
        </DraftHarness>,
      );
      const words = () => getByTestId("chat-composer-placeholder", HIDDEN_TOO).props.children;
      const label = () => getByTestId("chat-composer-input").props.accessibilityLabel;
      await act(async () => homeOnScreen.set(true));
      expect(words()).toBe("chat.placeholder_home");
      // A screen reader and Voice Control name the field by the words it shows.
      expect(label()).toBe("chat.placeholder_home");
      await act(async () => {
        jest.advanceTimersByTime(20_000);
      });
      expect(words()).toBe("chat.placeholder_home");
      await act(async () => homeOnScreen.set(false));
      expect(words()).toBe("chat.placeholder");
      expect(label()).toBe("chat.placeholder");
    } finally {
      homeOnScreen.set(false);
      jest.useRealTimers();
    }
  });

  it("grows to the next line when text reaches the end of the field", async () => {
    const { getByTestId } = await render(
      <DraftHarness input={"a".repeat(40)}>
        <ChatComposer {...baseProps} />
      </DraftHarness>,
    );
    expect(getByTestId("chat-composer-input")).toHaveStyle({ height: 24 });

    await fireEvent(getByTestId("chat-composer-input"), "layout", {
      nativeEvent: { layout: { x: 0, y: 0, width: 200, height: 44 } },
    });

    expect(getByTestId("chat-composer-input")).toHaveStyle({
      height: 48,
      paddingTop: 0,
    });
  });

  it("preserves leading indentation while typing a code block", async () => {

    const { getByTestId } = await render(
      <DraftHarness>
        <ChatComposer {...baseProps} />
      </DraftHarness>,
    );
    const composerInput = getByTestId("chat-composer-input");

    await fireEvent.changeText(composerInput, " ");
    expect(getByTestId("chat-composer-input").props.value).toBe(" ");
    await fireEvent.changeText(getByTestId("chat-composer-input"), "  const answer = 42;");
    expect(getByTestId("chat-composer-input").props.value).toBe("  const answer = 42;");
  });

  /** The row and the trailing buttons as a phone lays them out (jest runs no layout). */
  const layOut = async (view: Awaited<ReturnType<typeof render>>) => {
    const width = (w: number) => ({ nativeEvent: { layout: { width: w, height: 36 } } });
    await fireEvent(view.getByTestId("composer-input-row"), "layout", width(320));
    await fireEvent(view.getByTestId("composer-trailing-controls"), "layout", width(80));
  };

  it("is one row while the draft fits: + just before the field, then the buttons", async () => {
    for (const input of ["", "Hello there"]) {
      const view = await render(
        <DraftHarness input={input}>
          <ChatComposer {...baseProps} />
        </DraftHarness>,
      );
      await layOut(view);
      const ids = view
        .getByTestId("composer-input-row")
        .children.map((child) => (typeof child === "string" ? null : child.props.testID));
      expect(ids).toEqual(["composer-attachment-button", "chat-composer-field", "composer-trailing-controls"]);
      expect(view.queryByTestId("composer-controls-row")).toBeNull();
      await view.unmount();
    }
    // The thread's bottom inset clears the one row: 36 pt, the card's padding (it has no
    // border) and the shell's air.
    expect(COMPOSER_HEIGHT).toBe(56);
  });

  it("runs a wrapping draft end to end, over a row of the buttons", async () => {
    const view = await render(
      <DraftHarness input={"A long message that wraps ".repeat(4)}>
        <ChatComposer {...baseProps} />
      </DraftHarness>,
    );
    await layOut(view);
    const row = view.getByTestId("composer-input-row");
    expect(within(row).getByTestId("chat-composer-input")).toBeTruthy();
    expect(within(row).queryByTestId("composer-attachment-button")).toBeNull();
    const controls = view.getByTestId("composer-controls-row");
    expect(controls).toHaveStyle({ flexDirection: "row", justifyContent: "space-between" });
    const first = controls.children[0];
    expect(typeof first === "string" ? null : first?.props.testID).toBe("composer-attachment-button");
    expect(within(controls).getByLabelText("chat.send_a11y")).toBeTruthy();
  });

  it("keeps one typed line on the buttons' midline: the field does not stretch", async () => {
    const view = await render(
      <DraftHarness input="Hello there">
        <ChatComposer {...baseProps} />
      </DraftHarness>,
    );
    expect(StyleSheet.flatten(view.getByTestId("chat-composer-input").props.style).flex).toBeUndefined();
  });

  it("offers a full-height editor when the multiline input reaches its limit", async () => {
    const { getByTestId, getByLabelText } = await render(
      <DraftHarness input={"A long draft\n".repeat(20)}>
        <ChatComposer
          {...baseProps}
        />
      </DraftHarness>,
    );
    const composerInput = getByTestId("chat-composer-input");

    await fireEvent(composerInput, "contentSizeChange", {
      nativeEvent: { contentSize: { width: 240, height: 190 } },
    });

    expect(composerInput).toHaveStyle({ height: 144, paddingTop: 0 });
    expect(getByTestId("composer-expand").props.accessibilityState).toEqual({
      expanded: false,
    });

    await fireEvent.press(getByLabelText("rich.expand"));

    expect(getByTestId("composer-expand").props.accessibilityState).toEqual({
      expanded: true,
    });
    expect(getByTestId("chat-composer")).toHaveStyle({ top: 8 });
    expect(getByTestId("chat-composer-input")).toHaveStyle({
      flex: 1,
      minHeight: 0,
    });
    // Review of 2026-12-20: the full-height editor turned scrolling off, so a draft taller
    // than it could not be read or edited past its last visible line.
    expect(getByTestId("chat-composer-input").props.scrollEnabled).toBe(true);
    expect(getByLabelText("rich.collapse")).toBeTruthy();
  });

  it("uses Ionicon send and stop glyphs instead of text arrows", async () => {
    const { queryByText, getByLabelText, rerender } = await render(
      <DraftHarness input="hi">
        <ChatComposer {...baseProps} />
      </DraftHarness>,
    );
    expect(queryByText("↑")).toBeNull();
    expect(getByLabelText("chat.send_a11y")).toBeTruthy();

    await rerender(
      <DraftHarness input="hi">
        <ChatComposer {...baseProps} streaming />
      </DraftHarness>,
    );
    expect(queryByText("■")).toBeNull();
    expect(getByLabelText("chat.stop_a11y")).toBeTruthy();
  });

  it("has no math keyboard button: the + sheet's Math keyboard opens the pad", async () => {
    const { getByTestId, queryByTestId } = await render(
      <DraftHarness input="">
        <ChatComposer {...baseProps} voiceAvailable onVoicePress={jest.fn()} />
      </DraftHarness>,
    );
    expect(queryByTestId("math-keyboard-toggle")).toBeNull();
    expect(queryByTestId("math-keyboard-pad")).toBeNull();
    await openMathKeyboard();
    expect(getByTestId("math-keyboard-pad")).toBeTruthy();
  });

  it("toggles the symbol bar and inserts a fraction at the caret", async () => {
    const onInput = jest.fn();
    const { getByTestId, queryByTestId } = await render(
      <DraftHarness onInput={onInput}>
        <ChatComposer {...baseProps} />
      </DraftHarness>,
    );

    expect(queryByTestId("math-key-frac")).toBeNull();
    await openMathKeyboard();
    expect(getByTestId("math-keyboard-pad")).toBeTruthy();
    expect(getByTestId("math-keyboard-back")).toBeTruthy();
    expect(getByTestId("math-composer-caret")).toBeTruthy();
    expect(getByTestId("math-key-frac")).toBeTruthy();

    await fireEvent.press(getByTestId("math-key-frac"));
    expect(onInput).toHaveBeenCalledWith("$\\frac{}{}$");
    expect(getByTestId("math-keyboard-pad")).toBeTruthy();
  });

  it("switches tabs to reach trig functions", async () => {
    const onInput = jest.fn();
    const { getByTestId, queryByTestId } = await render(
      <DraftHarness onInput={onInput}>
        <ChatComposer {...baseProps} />
      </DraftHarness>,
    );
    await openMathKeyboard();
    expect(queryByTestId("math-key-sin")).toBeNull();
    await fireEvent.press(getByTestId("math-keyboard-tab-trig"));
    expect(getByTestId("math-key-sin")).toBeTruthy();
    await fireEvent.press(getByTestId("math-key-sin"));
    expect(onInput).toHaveBeenCalledWith("$\\sin()$");
  });

  it("renders a trig function once, not as a doubled name", async () => {
    const { getByTestId, getAllByTestId } = await render(
      <DraftHarness>
        <ChatComposer {...baseProps} />
      </DraftHarness>,
    );
    await openMathKeyboard();
    await fireEvent.press(getByTestId("math-keyboard-tab-trig"));
    await fireEvent.press(getByTestId("math-key-cos"));
    expect(getAllByTestId("math-group", HIDDEN_TOO)).toHaveLength(1);
  });

  it("sends a convert prompt on Send, not a computed answer", async () => {
    const onInput = jest.fn();
    const onSend = jest.fn();
    const { getByTestId, queryByTestId } = await render(
      <DraftHarness input="$7$" onInput={onInput}>
        <ChatComposer {...baseProps} onSend={onSend} />
      </DraftHarness>,
    );
    await openMathKeyboard();
    expect(getByTestId("composer-send")).toBeTruthy();
    await fireEvent.press(getByTestId("math-keyboard-tab-converter"));
    expect(getByTestId("math-converter")).toBeTruthy();
    expect(queryByTestId("composer-send")).toBeNull(); // the converter's own Send alone
    expect(getByTestId("math-converter-from-value").props.children).toBe("1");
    expect(getByTestId("math-converter-to-value").props.children).toBe("100");
    await fireEvent.press(getByTestId("math-converter-5"));
    expect(getByTestId("math-converter-from-value").props.children).toBe("5");
    expect(getByTestId("math-converter-to-value").props.children).toBe("500");
    await fireEvent.press(getByTestId("math-converter-ask"));
    // The draft under it is the next message: neither sent, cleared nor replaced.
    expect(onSend).toHaveBeenCalledWith("convert 5 m to cm", asConversion);
    expect(onInput).not.toHaveBeenCalled();
    expect(queryByTestId("math-converter")).toBeNull();
  });

  it("shows the conversion over the keys and leaves the draft under it as it was", async () => {
    const onInput = jest.fn();
    const { getByTestId, queryByTestId } = await render(
      <DraftHarness input="$7+5$" onInput={onInput}>
        <ChatComposer {...baseProps} />
      </DraftHarness>,
    );
    await openMathKeyboard();
    expect(getByTestId("composer-math-clear")).toBeTruthy();
    // The owner, 2026-12-26: the back arrow in place of ABC, and no Paste.
    expect(queryByTestId("math-keyboard-paste")).toBeNull();
    expect(queryByTestId("math-keyboard-abc")).toBeNull();
    await fireEvent.press(getByTestId("math-keyboard-tab-converter"));
    expect(within(getByTestId("math-converter-page")).getByTestId("math-converter-from-unit")).toBeTruthy();
    expect(within(getByTestId("math-keyboard-pad")).queryByTestId("math-converter-from-unit")).toBeNull();
    // Nothing here acts on the draft that is out of sight: no ✕, no answer, no typing.
    expect(queryByTestId("composer-math-clear")).toBeNull();
    expect(queryByTestId("math-live-answer")).toBeNull();
    expect(getByTestId("math-keyboard-back")).toBeTruthy();
    const draft = getByTestId("chat-composer-field", HIDDEN_TOO);
    expect(draft).toHaveStyle({ position: "absolute", opacity: 0 });
    expect(draft.props).toMatchObject({
      pointerEvents: "none", accessibilityElementsHidden: true, importantForAccessibility: "no-hide-descendants",
    });
    await fireEvent.changeText(getByTestId("chat-composer-input", HIDDEN_TOO), "$7+5$9");
    expect(onInput).not.toHaveBeenCalled();
    await fireEvent.press(getByTestId("math-converter-8"));
    await fireEvent.press(getByTestId("math-converter-swap"));
    expect(getByTestId("math-converter-from-value").props.children).toBe("800");
    expect(getByTestId("math-converter-to-value").props.children).toBe("8");

    await fireEvent.press(getByTestId("math-keyboard-tab-basics"));
    expect(queryByTestId("math-converter-page")).toBeNull();
    expect(getByTestId("chat-composer-input", HIDDEN_TOO).props.value).toBe("$7+5$");
  });

  it("gives every page one key height of at least 44pt, and the converter's four rows taller ones", async () => {
    const { getByTestId } = await render(<ChatComposer {...baseProps} />);
    await openMathKeyboard();
    const flat = (id: string) => {
      const style = getByTestId(id).props.style;
      return StyleSheet.flatten(typeof style === "function" ? style({ pressed: false }) : style);
    };
    const keyHeight = padKeyHeight(mathPadHeight(0));
    expect(keyHeight).toBeGreaterThanOrEqual(KEY_HEIGHT_MIN);
    expect(getByTestId("math-keyboard-tab-basics")).toHaveStyle({ minHeight: 44 });
    expect(getByTestId("math-keyboard-back")).toHaveStyle({ width: 44, height: 44 });
    for (const id of ["math-key-frac", "math-key-digit-7", "math-key-left", "math-key-right"]) {
      expect(flat(id).height).toBe(keyHeight);
    }
    await fireEvent.press(getByTestId("math-keyboard-tab-calc"));
    expect(flat("math-key-partial-x").height).toBe(keyHeight);
    await fireEvent.press(getByTestId("math-keyboard-tab-symbols"));
    expect(flat("math-key-cup").height).toBe(keyHeight);

    await fireEvent.press(getByTestId("math-keyboard-tab-converter"));
    for (const id of ["math-converter-0", "math-converter-dot", "math-converter-ask"]) {
      expect(flat(id).height).toBe(converterKeyHeight(mathPadHeight(0)));
      expect(flat(id).height).toBeGreaterThan(keyHeight);
    }
    expect(flat("math-converter-ask").flex).toBe(2);
    expect(flat("math-converter-from-unit").minHeight).toBe(44);
    expect(getByTestId("math-converter-swap")).toHaveStyle({ minWidth: 44, minHeight: 44 });

    await fireEvent.press(getByTestId("math-converter-from-unit"));
    expect(getByTestId("math-converter-picker-close")).toHaveStyle({ minWidth: 44, minHeight: 44 });
    expect(getByTestId("math-converter-cat-length")).toHaveStyle({ minHeight: 44 });
  });
  it.each(["light", "dark"] as const)("keeps the converter result green and actions on the %s theme", async (scheme) => {
    mockScheme = scheme;
    try {
      const { getByTestId } = await render(<ChatComposer {...baseProps} />);
      await openMathKeyboard();
      await fireEvent.press(getByTestId("math-keyboard-tab-converter"));
      const theme = scheme === "dark" ? darkTheme : lightTheme;
      expect(getByTestId("math-converter-to-value")).toHaveStyle({ color: ACCENTS.green[scheme].primary });
      expect(getByTestId("math-converter-from-value")).toHaveStyle({ color: theme.text });
      expect(getByTestId("math-converter-ask")).toHaveStyle({ backgroundColor: theme.primary });
      expect(getByTestId("math-converter-back-icon").props.color).toBe(theme.danger);
    } finally {
      mockScheme = null;
    }
  });

  it("draws the operations and the editing keys grey on the light theme and the rest white, delete in red", async () => {
    const { getByTestId } = await render(<ChatComposer {...baseProps} />);
    await openMathKeyboard();
    const flat = (style: unknown) =>
      StyleSheet.flatten(typeof style === "function" ? style({ pressed: false }) : style);
    const ink = [lightTheme.text, darkTheme.text];
    const white = [lightTheme.surface, darkTheme.surface];
    const back = getByTestId("math-key-backspace");
    const grey = [lightTheme.border, darkTheme.surface];
    // Delete is red (the owner, 2026-12-29).
    const red = [lightTheme.danger, darkTheme.danger];
    for (const id of ["digit-7", "frac", "eq", "lt", "pi"]) {
      expect(white).toContain(flat(getByTestId(`math-key-${id}`).props.style).backgroundColor);
    }
    for (const id of ["math-key-plus", "math-key-div", "math-key-enter", "math-key-left", "math-key-backspace"]) {
      expect(grey).toContain(flat(getByTestId(id).props.style).backgroundColor);
    }
    expect(red).toContain(within(back).getByTestId("math-key-backspace-icon").props.color);
    await fireEvent.press(getByTestId("math-keyboard-tab-converter"));
    expect(white).toContain(flat(getByTestId("math-converter-5").props.style).backgroundColor);
    for (const id of ["math-converter-AC", "math-converter-back"]) {
      expect(grey).toContain(flat(getByTestId(id).props.style).backgroundColor);
    }
    // Send is no key of the calculation: it wears the accent, as the composer's Send does.
    const send = getByTestId("math-converter-ask");
    expect([lightTheme.primary, darkTheme.primary]).toContain(flat(send.props.style).backgroundColor);
    expect(within(send).getByTestId("math-converter-ask-icon").props.name).toBe("arrow-up");
    expect(send.props.accessibilityLabel).toBe("chat.math_converter_send_a11y");
    const clear = within(getByTestId("math-converter-AC")).getByText("chat.math_converter_clear");
    expect(ink).toContain(flat(clear.props.style).color);
    const backIcon = within(getByTestId("math-converter-back")).getByTestId("math-converter-back-icon");
    expect(backIcon.props.name).toBe("backspace");
    expect(red).toContain(backIcon.props.color);
  });
  it("draws the first key where the caret of the empty page stood", async () => {
    const { getByTestId, queryByTestId } = await render(
      <DraftHarness>
        <ChatComposer {...baseProps} />
      </DraftHarness>,
    );
    await openMathKeyboard();
    type Node = { props: { style?: unknown }; children: (Node | string)[] };
    /** Everything that places the first thing on the line: its row, the edge before it, its box. */
    const place = (id: string) => {
      const row = getByTestId(id, HIDDEN_TOO) as unknown as Node;
      const [edge, piece] = row.children as Node[];
      const { minHeight, ...box } = StyleSheet.flatten(piece.props.style as never) as Record<string, unknown>;
      return [StyleSheet.flatten(row.props.style as never), StyleSheet.flatten(edge.props.style as never), box, minHeight];
    };
    const field = () => StyleSheet.flatten(getByTestId("chat-composer-field").props.style);
    const empty = { place: place("math-draft-empty"), field: field() };
    await fireEvent.press(getByTestId("math-key-digit-7"));
    expect(queryByTestId("math-draft-empty", HIDDEN_TOO)).toBeNull();
    const row = getByTestId("math-draft-preview", HIDDEN_TOO) as unknown as Node;
    const text = getByTestId("math-slot-text", HIDDEN_TOO) as unknown as Node;
    expect(empty.place[0]).toEqual(StyleSheet.flatten(row.props.style as never));
    expect(empty.place[1]).toEqual(StyleSheet.flatten((row.children[0] as Node).props.style as never));
    expect({ ...(empty.place[2] as object), minHeight: empty.place[3] }).toEqual(StyleSheet.flatten(text.props.style as never));
    expect(field()).toEqual(empty.field);
  });

  it("reports the open pad's own height for the attachment menu to rise over", async () => {
    const onMathChromeHeightChange = jest.fn();
    const { getByTestId } = await render(
      <DraftHarness>
        <ChatComposer {...baseProps} onMathChromeHeightChange={onMathChromeHeightChange} />
      </DraftHarness>,
    );
    expect(onMathChromeHeightChange.mock.calls.at(-1)?.[1]).toBe(0);
    await openMathKeyboard();
    const [empty, padHeight] = onMathChromeHeightChange.mock.calls.at(-1) ?? [];
    expect(padHeight).toBeGreaterThan(0);
    // The answer's row has its place from the start: the first key moves nothing.
    expect(empty).toBe(padHeight + MATH_LIVE_ANSWER_HEIGHT);
    await fireEvent.press(getByTestId("math-key-digit-7"));
    expect(onMathChromeHeightChange.mock.calls.at(-1)?.[0]).toBe(empty);
  });

  it("shows the draft's answer as each key lands, and keeps its room between answers", async () => {
    const onSend = jest.fn();
    const { getByTestId, getByLabelText, queryByTestId } = await render(
      <DraftHarness>
        <ChatComposer {...baseProps} onSend={onSend} />
      </DraftHarness>,
    );
    expect(queryByTestId("math-live-answer")).toBeNull();
    await openMathKeyboard();
    expect(getByTestId("math-live-answer")).toBeTruthy();
    type Node = { children: (Node | string)[] };
    const text = (node: Node | string): string =>
      typeof node === "string" ? node : node.children.map(text).join("");
    // MathText spaces with a thin space; read it as a plain one.
    const answer = () => text(getByTestId("math-live-answer") as unknown as Node).replace(/\s+/g, " ");
    const press = async (...keys: string[]) => {
      for (const key of keys) await fireEvent.press(getByTestId(`math-key-${key}`));
    };
    await press("digit-3", "plus", "digit-1", "times", "digit-2");
    expect(answer()).toBe("= 5");
    // At the bottom, between + and Send, in the green accent whatever accent the app wears.
    const row = getByTestId("composer-controls-row");
    expect(within(row).getByTestId("math-live-answer")).toBeTruthy();
    type Inked = { props?: { style?: unknown; color?: string; fill?: string }; children?: (Inked | string)[] };
    const inks = (node: Inked | string): (string | undefined)[] =>
      typeof node === "string"
        ? []
        : [
            (StyleSheet.flatten(node.props?.style as never) as { color?: string } | undefined)?.color,
            node.props?.color,
            node.props?.fill,
            ...(node.children ?? []).flatMap(inks),
          ];
    expect(inks(getByTestId("math-live-answer") as unknown as Inked)).toContain(ACCENTS.green.light.primary);
    await press("plus", "digit-2");
    expect(answer()).toBe("= 7");
    await press("plus");
    expect(answer()).toBe("");
    expect(getByTestId("math-live-answer").props.accessible).toBe(false);
    await press("backspace");
    expect(answer()).toBe("= 7");
    expect(getByTestId("math-live-answer").props.accessibilityLabel).toBe("chat.math_live_answer_a11y");
    expect(onSend).not.toHaveBeenCalled();
    await fireEvent.press(getByLabelText("chat.send_a11y"));
    expect(onSend).toHaveBeenCalledTimes(1);
    expect(queryByTestId("math-live-answer")).toBeNull();
  });

  it("says a value is undefined, and shows each branch of ±", async () => {
    const { getByTestId } = await render(
      <DraftHarness>
        <ChatComposer {...baseProps} />
      </DraftHarness>,
    );
    await openMathKeyboard();
    type Node = { children: (Node | string)[] };
    const text = (node: Node | string): string =>
      typeof node === "string" ? node : node.children.map(text).join("");
    const answer = () => text(getByTestId("math-live-answer") as unknown as Node).replace(/\s+/g, " ");
    const press = async (...keys: string[]) => {
      for (const key of keys) await fireEvent.press(getByTestId(`math-key-${key}`));
    };
    await press("digit-1", "div", "digit-0");
    // In the app's language: the test's t gives the key, `chat.math_live_undefined`, drawn
    // as plain letters.
    expect(answer()).toContain("mathliveundefined");
    expect(getByTestId("math-live-answer").props.accessibilityLabel).toBe("chat.math_live_answer_a11y");
    await press("backspace", "backspace");
    await fireEvent(getByTestId("math-key-plus"), "longPress");
    await fireEvent.press(getByTestId("math-choice-pm"));
    await press("digit-1");
    expect(answer()).toBe("1 − 1 = 0, 1 + 1 = 2");
  });

  it("opens full height with the math keyboard, and leaves the thread free to scroll once folded", async () => {
    const { getByTestId, queryByTestId } = await render(<ChatComposer {...baseProps} />);
    await openMathKeyboard();
    expect(getByTestId("math-keyboard-pad")).toBeTruthy();
    // The whole screen, the strip under the status bar included, the draft over the pad.
    const block = () => StyleSheet.flatten(getByTestId("chat-composer").props.style);
    const top = () => block().paddingTop;
    expect(block().top).toBe(0);
    expect(top()).toBeGreaterThan(0);
    // An emptied draft does not fold it while the keyboard is open.
    await fireEvent.press(getByTestId("math-key-digit-3"));
    await fireEvent.press(getByTestId("math-key-backspace"));
    expect(top()).toBeGreaterThan(0);
    // The pad keeps it full height: no expand control beside it (the owner, 2026-11-23).
    expect(queryByTestId("composer-expand")).toBeNull();
    expect(queryByTestId("math-keyboard-dismiss")).toBeNull();
    await fireEvent.press(getByTestId("math-keyboard-back"));
    expect(queryByTestId("math-keyboard-pad")).toBeNull();
    await fireEvent(getByTestId("chat-composer-input"), "focus");
    expect(queryByTestId("math-keyboard-pad")).toBeNull();
  });

  it("minimizes the math keyboard while a reply is streaming", async () => {
    const onStop = jest.fn();
    const { getByTestId, getByLabelText, queryByTestId, rerender } = await render(
      <ChatComposer {...baseProps} onStop={onStop} />,
    );
    await openMathKeyboard();
    expect(getByTestId("math-keyboard-pad")).toBeTruthy();

    await rerender(<ChatComposer {...baseProps} streaming onStop={onStop} />);
    expect(queryByTestId("math-keyboard-pad")).toBeNull();
    expect(getByLabelText("chat.stop_a11y")).toBeTruthy();

    await openMathKeyboard();
    expect(queryByTestId("math-keyboard-pad")).toBeNull();
    await fireEvent.press(getByLabelText("chat.stop_a11y"));
    expect(onStop).toHaveBeenCalled();
  });

  it("asks a conversion over a draft too long to send", async () => {
    const onSend = jest.fn();
    const { getByTestId, queryByTestId } = await render(
      <DraftHarness input={"a".repeat(40_000)} onInput={jest.fn()}>
        <ChatComposer {...baseProps} onSend={onSend} />
      </DraftHarness>,
    );
    await openMathKeyboard();
    expect(getByTestId("composer-too-long")).toBeTruthy();
    await fireEvent.press(getByTestId("math-keyboard-tab-converter"));
    expect(queryByTestId("composer-too-long")).toBeNull();
    await fireEvent.press(getByTestId("math-converter-ask"));
    expect(onSend).toHaveBeenCalledWith("convert 1 m to cm", asConversion);
  });

  // Review of #3259: the draft's answer was asked for again after a look at the converter.
  it("keeps the draft's answer over a visit to the converter", async () => {
    const calculate = jest.mocked(api.calculate);
    calculate.mockClear();
    const { getByTestId } = await render(
      <DraftHarness input="$x^{2}=4$"><ChatComposer {...baseProps} /></DraftHarness>,
    );
    await openMathKeyboard();
    await waitFor(() => expect(calculate).toHaveBeenCalledTimes(1));
    await fireEvent.press(getByTestId("math-keyboard-tab-converter"));
    await fireEvent.press(getByTestId("math-keyboard-tab-basics"));
    await act(async () => { await new Promise((done) => setTimeout(done, 450)); });
    expect(calculate).toHaveBeenCalledTimes(1);
  });

  it("drops an offline conversion's retry once the conversion is changed, put back or not", async () => {
    const onSend = jest.fn();
    const { getByTestId } = await render(<ChatComposer {...baseProps} isOffline onSend={onSend} />);
    await openMathKeyboard();
    await fireEvent.press(getByTestId("math-keyboard-tab-converter"));
    await fireEvent.press(getByTestId("math-converter-5"));
    await fireEvent.press(getByTestId("math-converter-ask"));
    const { stillAsked } = onSend.mock.calls[0][1];
    expect(stillAsked()).toBe(true);
    await fireEvent.press(getByTestId("math-converter-6"));
    await fireEvent.press(getByTestId("math-converter-back"));
    expect(getByTestId("math-converter-from-value").props.children).toBe("5");
    expect(stillAsked()).toBe(false);
  });

  it("keeps an offline conversion's retry over a look at another tab", async () => {
    const onSend = jest.fn();
    const { getByTestId } = await render(<ChatComposer {...baseProps} isOffline onSend={onSend} />);
    await openMathKeyboard();
    await fireEvent.press(getByTestId("math-keyboard-tab-converter"));
    await fireEvent.press(getByTestId("math-converter-ask"));
    await fireEvent.press(getByTestId("math-keyboard-tab-basics"));
    await fireEvent.press(getByTestId("math-keyboard-tab-converter"));
    expect(onSend.mock.calls[0][1].stillAsked()).toBe(true);
  });

  it("hides a waiting photo over a conversion, which does not send it", async () => {
    const photo = { localUri: "file://a.jpg", contentType: "image/jpeg", fileName: "a.jpg", kind: "image" as const };
    const { getByTestId, queryByTestId } = await render(<ChatComposer {...baseProps} pendingAttachment={photo} />);
    await openMathKeyboard();
    expect(queryByTestId("attachment-preview")).toBeTruthy();
    await fireEvent.press(getByTestId("math-keyboard-tab-converter"));
    expect(queryByTestId("attachment-preview")).toBeNull();
  });

  it("asks the number the result is worked from, a unit picked between swaps or not", async () => {
    const onSend = jest.fn();
    const { getByTestId } = await render(<ChatComposer {...baseProps} isOffline onSend={onSend} />);
    await openMathKeyboard();
    await fireEvent.press(getByTestId("math-keyboard-tab-converter"));
    for (const digit of "123456789") await fireEvent.press(getByTestId(`math-converter-${digit}`));
    await fireEvent.press(getByTestId("math-converter-swap"));
    await fireEvent.press(getByTestId("math-converter-to-unit"));
    await fireEvent.press(getByTestId("math-converter-unit-km"));
    const before = getByTestId("math-converter-to-value").props.children;
    await fireEvent.press(getByTestId("math-converter-swap"));
    await fireEvent.press(getByTestId("math-converter-swap"));
    expect(getByTestId("math-converter-to-value").props.children).toBe(before);
    await fireEvent.press(getByTestId("math-converter-ask"));
    expect(onSend).toHaveBeenLastCalledWith("convert 12345678900 cm to km", asConversion);
  });

  it("keeps a long number as typed over two swaps, and asks a swapped one in full", async () => {
    const onSend = jest.fn();
    const { getByTestId } = await render(<ChatComposer {...baseProps} isOffline onSend={onSend} />);
    await openMathKeyboard();
    await fireEvent.press(getByTestId("math-keyboard-tab-converter"));
    for (const digit of "123456789") await fireEvent.press(getByTestId(`math-converter-${digit}`));
    await fireEvent.press(getByTestId("math-converter-swap"));
    await fireEvent.press(getByTestId("math-converter-ask"));
    expect(onSend).toHaveBeenLastCalledWith("convert 12345678900 cm to m", asConversion);
    await fireEvent.press(getByTestId("math-converter-swap"));
    expect(getByTestId("math-converter-from-value").props.children).toBe("123456789");
    await fireEvent.press(getByTestId("math-converter-ask"));
    expect(onSend).toHaveBeenLastCalledWith("convert 123456789 m to cm", asConversion);
  });

  it.each([
    ["the day's limit", { quotaBlocked: true }], ["a send under way", { sendBusy: true }],
    ["a file being picked", { attachPicking: true }],
  ])("holds the conversion's Send, and the keyboard open, during %s", async (_why, held) => {
    const onSend = jest.fn();
    const { getByTestId } = await render(<ChatComposer {...baseProps} {...held} onSend={onSend} />);
    await openMathKeyboard();
    await fireEvent.press(getByTestId("math-keyboard-tab-converter"));
    await fireEvent.press(getByTestId("math-converter-ask"));
    expect(onSend).not.toHaveBeenCalled();
    expect(getByTestId("math-converter-page")).toBeTruthy();
  });

  it("asks with the units picked, each on its own side", async () => {
    const onSend = jest.fn();
    const { getByTestId } = await render(<ChatComposer {...baseProps} onSend={onSend} />);
    await openMathKeyboard();
    await fireEvent.press(getByTestId("math-keyboard-tab-converter"));
    await fireEvent.press(getByTestId("math-converter-to-unit"));
    await fireEvent.press(getByTestId("math-converter-unit-km"));
    await fireEvent.press(getByTestId("math-converter-from-unit"));
    await fireEvent.press(getByTestId("math-converter-unit-mm"));
    await fireEvent.press(getByTestId("math-converter-ask"));
    expect(onSend).toHaveBeenCalledWith("convert 1 mm to km", asConversion);
  });

  it("reopens the Converter tab after the back arrow, on the last conversion", async () => {
    const { getByTestId, queryByTestId } = await render(<ChatComposer {...baseProps} />);
    const typed = () => getByTestId("math-converter-from-value").props.children;
    await openMathKeyboard();
    await fireEvent.press(getByTestId("math-keyboard-tab-converter"));
    await fireEvent.press(getByTestId("math-converter-8"));
    expect(typed()).toBe("8");
    await fireEvent.press(getByTestId("math-keyboard-back"));
    expect(queryByTestId("math-converter")).toBeNull();
    await openMathKeyboard();
    // Kept, so a conversion whose send failed can be sent again; the first digit starts anew.
    expect(typed()).toBe("8");
    await fireEvent.press(getByTestId("math-converter-5"));
    expect(typed()).toBe("5");
    // 12 cut to 1 is still the number being typed; cut away whole, the next one is new.
    for (const key of ["AC", "1", "2", "back", "3"]) await fireEvent.press(getByTestId(`math-converter-${key}`));
    expect(typed()).toBe("13");
    for (const key of ["back", "back", "5"]) await fireEvent.press(getByTestId(`math-converter-${key}`));
    expect(typed()).toBe("5");
    await fireEvent.press(getByTestId("math-keyboard-tab-basics"));
    await fireEvent.press(getByTestId("math-keyboard-tab-converter"));
    expect(typed()).toBe("5");
  });

  it("opens the unit list in a sheet, not inside the pad", async () => {
    const { getByTestId, queryByTestId } = await render(<ChatComposer {...baseProps} />);
    await openMathKeyboard();
    await fireEvent.press(getByTestId("math-keyboard-tab-converter"));
    expect(queryByTestId("math-converter-picker")).toBeNull();
    await fireEvent.press(getByTestId("math-converter-from-unit"));
    expect(getByTestId("math-converter-picker")).toBeTruthy();
    expect(getByTestId("math-converter-unit-km")).toBeTruthy();
    expect(getByTestId("math-converter-numpad")).toBeTruthy();
    const lengthHeight = StyleSheet.flatten(getByTestId("math-converter-picker").props.style).height;
    await fireEvent.press(getByTestId("math-converter-cat-speed"));
    expect(getByTestId("math-converter-unit-kmh")).toBeTruthy();
    await fireEvent.press(getByTestId("math-converter-cat-temperature"));
    expect(getByTestId("math-converter-unit-c")).toBeTruthy();
    expect(StyleSheet.flatten(getByTestId("math-converter-picker").props.style).height).toBe(
      lengthHeight,
    );
  });

  it("keeps digits and operators on Basics, and every page on the same grid", async () => {
    const { getByTestId, queryByTestId } = await render(<ChatComposer {...baseProps} />);
    await openMathKeyboard();
    for (const id of ["digit-7", "digit-0", "plus", "minus", "times", "div", "eq", "var-x", "frac"]) {
      expect(getByTestId(`math-key-${id}`)).toBeTruthy();
    }
    expect(queryByTestId("math-keyboard-123")).toBeNull();
    for (const tab of ["symbols", "trig", "calc", "greek"]) {
      await fireEvent.press(getByTestId(`math-keyboard-tab-${tab}`));
      expect(getByTestId("math-key-left")).toBeTruthy();
      expect(getByTestId("math-key-right")).toBeTruthy();
      expect(getByTestId("math-key-backspace")).toBeTruthy();
      const digits = tab === "trig" || tab === "calc";
      expect(queryByTestId("math-key-digit-7") !== null).toBe(digits);
    }
    await fireEvent.press(getByTestId("math-keyboard-tab-trig"));
    for (const id of ["cot", "sec", "theta", "deg", "frac", "digit-7", "plus"]) {
      expect(getByTestId(`math-key-${id}`)).toBeTruthy();
    }
    await fireEvent.press(getByTestId("math-keyboard-tab-calc"));
    for (const id of ["der", "int", "lim", "euler", "prime", "digit-7", "plus"]) {
      expect(getByTestId(`math-key-${id}`)).toBeTruthy();
    }
  });
});

describe("ChatComposer math pad and the phone's keyboard", () => {
  /** The composer field's focus calls (the jest TextInput shares one mock across instances). */
  let focus: jest.SpyInstance;

  beforeEach(() => {
    jest.useFakeTimers();
    // Already a jest mock on the shared prototype: spyOn hands it back with its old calls.
    focus = jest.spyOn(TextInput.prototype, "focus");
    focus.mockReset();
  });

  afterEach(() => {
    jest.useRealTimers();
    jest.restoreAllMocks();
  });

  /** Every queued frame runs: what a test checks is where the field ends up. */
  const settle = () =>
    act(async () => {
      jest.runAllTimers();
    });

  /** What the composer showed each time a focus landed on the field. */
  function watchFocus(view: Awaited<ReturnType<typeof render>>) {
    const landed: { padUp: boolean; asksForKeyboard: boolean }[] = [];
    focus.mockImplementation(() => {
      landed.push({
        padUp: view.queryByTestId("math-keyboard-pad") !== null,
        asksForKeyboard: view.getByTestId("chat-composer-input").props.showSoftInputOnFocus,
      });
    });
    return landed;
  }

  it("on Android opens the pad with the field unfocused, and the back arrow focuses it for the phone's keyboard", async () => {
    jest.replaceProperty(Platform, "OS", "android");
    const view = await render(<ChatComposer {...baseProps} />);
    const landed = watchFocus(view);
    await openMathKeyboard();
    await settle();
    expect(view.getByTestId("math-keyboard-pad")).toBeTruthy();
    expect(landed).toEqual([]);

    await fireEvent.press(view.getByTestId("math-keyboard-back"));
    await settle();
    expect(view.queryByTestId("math-keyboard-pad")).toBeNull();
    expect(landed).toEqual([{ padUp: false, asksForKeyboard: true }]);
  });

  it("on Android leaves the field to the pad when it is opened again before the back arrow's focus lands", async () => {
    jest.replaceProperty(Platform, "OS", "android");
    const view = await render(<ChatComposer {...baseProps} />);
    const landed = watchFocus(view);
    await openMathKeyboard();
    await settle();
    await fireEvent.press(view.getByTestId("math-keyboard-back"));
    await openMathKeyboard();
    await settle();

    expect(view.getByTestId("math-keyboard-pad")).toBeTruthy();
    expect(landed).toEqual([]);
  });

  it("on iOS keeps the field focused under the pad, as before", async () => {
    jest.replaceProperty(Platform, "OS", "ios");
    const view = await render(<ChatComposer {...baseProps} />);
    const landed = watchFocus(view);
    await openMathKeyboard();
    await settle();

    expect(landed).toEqual([{ padUp: true, asksForKeyboard: false }]);
  });

  it("scrolls the pad's page to the caret above and below what it shows, and not when it is in view", async () => {
    const scrollTo = jest.spyOn(ScrollView.prototype, "scrollTo").mockImplementation(() => undefined);
    const caretTop = { y: 0 };
    const measure = jest
      .spyOn(View.prototype, "measureLayout")
      .mockImplementation((_to: unknown, onSuccess: unknown) => {
        (onSuccess as (x: number, y: number, width: number, height: number) => void)(0, caretTop.y, 2, 30);
      });
    const view = await render(<DraftHarness input={"$1+2+3$"}><ChatComposer {...baseProps} /></DraftHarness>);
    await openMathKeyboard();
    const page = view.getByTestId("math-draft-page", HIDDEN_TOO);
    expect(view.getAllByText(/3/, HIDDEN_TOO).some((node) => StyleSheet.flatten(node.props.style)?.fontSize === PAD_DRAFT_SIZE)).toBe(true);
    await fireEvent(page, "layout", { nativeEvent: { layout: { height: 200 } } });
    const placed = async (y: number, scrolled: number) => {
      scrollTo.mockClear();
      caretTop.y = y;
      await fireEvent.scroll(page, { nativeEvent: { contentOffset: { y: scrolled } } });
      const caret = view.getAllByTestId(/^math-slot.*-caret/, HIDDEN_TOO)[0]!;
      await fireEvent(caret, "layout", { nativeEvent: { layout: { width: 2, height: 30 } } });
      return scrollTo.mock.calls.map(([to]) => (to as { y: number }).y);
    };
    expect(await placed(400, 0)).toEqual([254]);
    // Only what has scrolled up fades out under the back arrow.
    expect(view.queryByTestId("math-draft-page-fade", HIDDEN_TOO)).toBeNull();
    expect(await placed(100, 254)).toEqual([76]);
    expect(view.getByTestId("math-draft-page-fade", HIDDEN_TOO)).toBeTruthy();
    expect(await placed(100, 40)).toEqual([]);
    // At the draft's end the page keeps the end in view as the draft grows.
    const toEnd = jest.spyOn(ScrollView.prototype, "scrollToEnd").mockImplementation(() => undefined);
    await fireEvent.press(view.getByTestId("math-slot-after", HIDDEN_TOO));
    await fireEvent(page, "contentSizeChange", 300, 500);
    expect(toEnd).toHaveBeenCalledTimes(1);
    await fireEvent.press(view.getByTestId("math-slot-before", HIDDEN_TOO));
    await fireEvent(page, "contentSizeChange", 300, 600);
    expect(toEnd).toHaveBeenCalledTimes(1);
    toEnd.mockRestore();
    scrollTo.mockRestore();
    measure.mockRestore();
  });
});
