import { Dimensions, Pressable } from "react-native";
import * as Clipboard from "expo-clipboard";
import { act, configure, fireEvent, render, screen, within, waitFor } from "@testing-library/react-native";

import { mathKeyboardRequests } from "@/features/chat/model/mathKeyboardRequest";
import { ChatComposer } from "@/features/chat/components/ChatComposer";
import { useComposerDraftApi } from "@/features/chat/context/ComposerDraftContext";
import { SEND_ECHO_MS } from "@/features/chat/model/composerSendEcho";
import { DraftHarness } from "./DraftHarness";

// These tests drive the math preview, which is hidden from screen readers (the text
// field reads the draft), so queries look inside hidden views.
configure({ defaultIncludeHiddenElements: true });


/** The + sheet's "Math keyboard" row: the composer opens its pad. */
const openMathKeyboard = () =>
  act(async () => {
    mathKeyboardRequests.emit();
  });

jest.mock("@/features/chat/model/firstRun", () => ({ useFirstRun: () => false }));
jest.mock("@/lib/api", () => ({ api: { calculate: jest.fn(async () => ({ kind: null, latex: "" })) } }));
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

jest.mock("@/features/speech/components/VoiceMicButton", () => ({
  VoiceMicButton: () => null,
}));

jest.mock("@/features/attachments/components/ComposerAttachmentPreview", () => ({
  ComposerAttachmentPreview: () => null,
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

/** Holds a key on the math pad, then taps one of the choices it opens. */
async function holdFor(key: string, choice: string) {
  await fireEvent(screen.getByTestId(`math-key-${key}`), "longPress");
  await fireEvent.press(screen.getByTestId(`math-choice-${choice}`));
}

describe("ChatComposer math keyboard", () => {
  beforeEach(() => {
    jest.clearAllMocks();
  });

  it("renders the draft as math, not raw LaTeX", async () => {
    const { getByTestId } = await render(
      <DraftHarness input={"$\\frac{1}{2}$"}>
        <ChatComposer {...baseProps} />
      </DraftHarness>,
    );
    await openMathKeyboard();
    expect(getByTestId("math-draft-preview")).toBeTruthy();
    expect(getByTestId("math-frac")).toBeTruthy();
    expect(getByTestId("math-vinculum")).toBeTruthy();
  });

  it("does not render a pasted physics word problem as stacked math", async () => {
    const pasted =
      "A car starts from rest and accelerates at a constant rate of 1.2 m/s². How long does it take the car to travel a distance of 500 meters?";
    const { queryByTestId } = await render(
      <DraftHarness input={pasted}>
        <ChatComposer {...baseProps} />
      </DraftHarness>,
    );
    expect(queryByTestId("math-draft-preview")).toBeNull();
  });

  it("puts the caret in the numerator, then → continues the expression after the fraction", async () => {
    let latest = "";
    const { getByTestId } = await render(
      <DraftHarness onInput={(text) => { latest = text; }}>
        <ChatComposer {...baseProps} />
      </DraftHarness>,
    );
    await openMathKeyboard();
    await fireEvent.press(getByTestId("math-key-frac"));
    expect(getByTestId("math-slot-num-caret")).toBeTruthy();
    expect(getByTestId("math-slot-den-placeholder")).toBeTruthy();
    await fireEvent.press(getByTestId("math-key-digit-1"));
    await fireEvent.press(getByTestId("math-slot-den"));
    await fireEvent.press(getByTestId("math-key-digit-2"));
    expect(getByTestId("math-slot-num")).toBeTruthy();
    expect(getByTestId("math-slot-den")).toBeTruthy();
    await fireEvent.press(getByTestId("math-key-right"));
    await fireEvent.press(getByTestId("math-key-times"));
    await fireEvent.press(getByTestId("math-key-digit-2"));
    expect(latest).toBe("$\\frac{1}{2}\\times 2$");
    expect(getByTestId("math-slot-after")).toBeTruthy();
  });

  it("tabs to the denominator and back to the numerator", async () => {
    const { getByTestId, queryByTestId } = await render(
      <DraftHarness>
        <ChatComposer {...baseProps} />
      </DraftHarness>,
    );
    await openMathKeyboard();
    await fireEvent.press(getByTestId("math-key-frac"));
    expect(getByTestId("math-slot-num-caret")).toBeTruthy();
    await fireEvent.press(getByTestId("math-slot-den"));
    expect(getByTestId("math-slot-den-caret")).toBeTruthy();
    expect(queryByTestId("math-slot-num-caret")).toBeNull();
    await fireEvent.press(getByTestId("math-slot-num"));
    expect(getByTestId("math-slot-num-caret")).toBeTruthy();
  });

  it("does not show raw latex after deleting an empty cos", async () => {
    let latest = "";
    const { getByTestId, queryByText } = await render(
      <DraftHarness onInput={(text) => { latest = text; }}>
        <ChatComposer {...baseProps} />
      </DraftHarness>,
    );
    await openMathKeyboard();
    await fireEvent.press(getByTestId("math-keyboard-tab-trig"));
    await fireEvent.press(getByTestId("math-key-cos"));
    await fireEvent.press(getByTestId("math-key-backspace"));
    expect(latest).not.toMatch(/\\cos/);
    expect(queryByText("\\cos")).toBeNull();
  });

  it("shows a tappable box for square root, not only for fractions", async () => {
    const { getByTestId } = await render(
      <DraftHarness>
        <ChatComposer {...baseProps} />
      </DraftHarness>,
    );
    await openMathKeyboard();
    await fireEvent.press(getByTestId("math-key-sqrt"));
    expect(getByTestId("math-slot-sqrt-caret")).toBeTruthy();
  });

  it("keeps the radical bar after a digit is typed into the root", async () => {
    const { getByTestId, queryByText } = await render(
      <DraftHarness>
        <ChatComposer {...baseProps} />
      </DraftHarness>,
    );
    await openMathKeyboard();
    await fireEvent.press(getByTestId("math-key-sqrt"));
    await fireEvent.press(getByTestId("math-key-digit-8"));
    expect(getByTestId("math-sqrt")).toBeTruthy();
    expect(getByTestId("math-radical-glyph")).toBeTruthy();
    expect(getByTestId("math-sqrt-radicand")).toBeTruthy();
    // The draft draws the radical; the √ text belongs only to the keys.
    expect(within(getByTestId("math-draft-preview")).queryByText("√")).toBeNull();
    expect(getByTestId("math-slot-sqrt")).toBeTruthy();
    expect(queryByText(/\\sqrt/)).toBeNull();
  });

  it("ⁿ√ opens an nth-root index box", async () => {
    const { getByTestId } = await render(
      <DraftHarness>
        <ChatComposer {...baseProps} />
      </DraftHarness>,
    );
    await openMathKeyboard();
    await holdFor("sqrt", "nroot");
    expect(getByTestId("math-slot-nroot-index")).toBeTruthy();
  });

  it("moves into the radicand after filling the nth-root index with π", async () => {
    const { getByTestId, queryByTestId } = await render(
      <DraftHarness>
        <ChatComposer {...baseProps} />
      </DraftHarness>,
    );
    await openMathKeyboard();
    await holdFor("sqrt", "nroot");
    expect(getByTestId("math-slot-nroot-index-caret")).toBeTruthy();
    await fireEvent.press(getByTestId("math-key-pi"));
    expect(queryByTestId("math-slot-nroot-index-caret")).toBeNull();
    expect(getByTestId("math-slot-sqrt-caret")).toBeTruthy();
  });

  it("second ⁿ√ tap moves from a filled index into the radicand", async () => {
    const { getByTestId } = await render(
      <DraftHarness>
        <ChatComposer {...baseProps} />
      </DraftHarness>,
    );
    await openMathKeyboard();
    await holdFor("sqrt", "nroot");
    await fireEvent.press(getByTestId("math-key-digit-3"));
    expect(getByTestId("math-slot-nroot-index-caret-end")).toBeTruthy();
    await holdFor("sqrt", "nroot");
    expect(getByTestId("math-slot-sqrt-caret")).toBeTruthy();
  });

  it("° on an empty composer inserts a base box", async () => {
    let latest = "";
    const { getByTestId } = await render(
      <DraftHarness onInput={(text) => { latest = text; }}>
        <ChatComposer {...baseProps} />
      </DraftHarness>,
    );
    await openMathKeyboard();
    await fireEvent.press(getByTestId("math-keyboard-tab-trig"));
    await fireEvent.press(getByTestId("math-key-deg"));
    expect(latest).toBe("$^{\\circ}$");
    await fireEvent.press(getByTestId("math-keyboard-tab-basics"));
    await fireEvent.press(getByTestId("math-key-digit-3"));
    expect(latest).toBe("$3^{\\circ}$");
  });

  it("logₙ auto-advances from the base into the argument after π", async () => {
    let latest = "";
    const { getByTestId } = await render(
      <DraftHarness onInput={(text) => { latest = text; }}>
        <ChatComposer {...baseProps} />
      </DraftHarness>,
    );
    await openMathKeyboard();
    await fireEvent.press(getByTestId("math-keyboard-tab-calc"));
    await holdFor("ln", "logn");
    await fireEvent.press(getByTestId("math-keyboard-tab-basics"));
    await fireEvent.press(getByTestId("math-key-pi"));
    expect(latest).toBe("$\\log_{\\pi }()$");
    expect(getByTestId("math-slot-group-caret")).toBeTruthy();
  });

  it("types a comma and y from the number pad", async () => {
    const { getByTestId } = await render(
      <DraftHarness>
        <ChatComposer {...baseProps} />
      </DraftHarness>,
    );
    await openMathKeyboard();
    await fireEvent.press(getByTestId("math-key-var-y"));
    await fireEvent.press(getByTestId("math-key-comma"));
    expect(getByTestId("chat-composer-input").props.value).toBe("$y,$");
  });

  it("shows a gray box for the empty exponent until it is focused", async () => {
    const { getByTestId, queryByTestId } = await render(
      <DraftHarness>
        <ChatComposer {...baseProps} />
      </DraftHarness>,
    );
    await openMathKeyboard();
    await fireEvent.press(getByTestId("math-key-sup"));
    expect(getByTestId("math-slot-sup-caret")).toBeTruthy();
    expect(queryByTestId("math-slot-sup-placeholder")).toBeNull();
  });

  it("xⁿ on an empty composer shows a base x and an exponent box", async () => {
    let latest = "";
    const { getByTestId } = await render(
      <DraftHarness onInput={(text) => { latest = text; }}>
        <ChatComposer {...baseProps} />
      </DraftHarness>,
    );
    await openMathKeyboard();
    await fireEvent.press(getByTestId("math-key-sup"));
    expect(latest).toBe("$x^{}$");
    expect(getByTestId("math-draft-preview")).toBeTruthy();
    expect(getByTestId("math-sup")).toBeTruthy();
    expect(getByTestId("math-slot-sup-caret")).toBeTruthy();
  });

  it("shows a caret in the subscript box", async () => {
    const { getByTestId } = await render(
      <DraftHarness>
        <ChatComposer {...baseProps} />
      </DraftHarness>,
    );
    await openMathKeyboard();
    await holdFor("sup", "sub");
    expect(getByTestId("math-slot-sub-caret")).toBeTruthy();
  });

  it("moves the blue caret to the denominator when that box is tapped", async () => {
    const { getByTestId, queryByTestId } = await render(
      <DraftHarness>
        <ChatComposer {...baseProps} />
      </DraftHarness>,
    );
    await openMathKeyboard();
    await fireEvent.press(getByTestId("math-key-frac"));
    expect(getByTestId("math-slot-num-caret")).toBeTruthy();
    expect(getByTestId("math-slot-den-placeholder")).toBeTruthy();
    await fireEvent.press(getByTestId("math-slot-den"));
    expect(queryByTestId("math-slot-num-caret")).toBeNull();
    expect(getByTestId("math-slot-num-placeholder")).toBeTruthy();
    expect(getByTestId("math-slot-den-caret")).toBeTruthy();
  });

  it("backspaces a fraction without showing raw LaTeX", async () => {
    let latest = "";
    const { getByTestId, queryByTestId } = await render(
      <DraftHarness onInput={(text) => { latest = text; }}>
        <ChatComposer {...baseProps} />
      </DraftHarness>,
    );
    await openMathKeyboard();
    await fireEvent.press(getByTestId("math-key-frac"));
    await fireEvent.press(getByTestId("math-key-digit-8"));
    await fireEvent.press(getByTestId("math-slot-den"));
    await fireEvent.press(getByTestId("math-key-digit-8"));
    await fireEvent.press(getByTestId("math-key-backspace"));
    expect(latest).toBe("$\\frac{8}{}$");
    expect(getByTestId("math-frac")).toBeTruthy();
    await fireEvent.press(getByTestId("math-key-backspace"));
    expect(latest).toBe("$\\frac{}{}$");
    await fireEvent.press(getByTestId("math-key-backspace"));
    expect(latest).toBe("");
    expect(queryByTestId("math-draft-preview")).toBeNull();
  });

  it("lets you tap the front of the draft and delete the first digit", async () => {
    let latest = "";
    const { getByTestId } = await render(
      <DraftHarness onInput={(text) => { latest = text; }}>
        <ChatComposer {...baseProps} />
      </DraftHarness>,
    );
    await openMathKeyboard();
    await fireEvent.press(getByTestId("math-key-frac"));
    await fireEvent.press(getByTestId("math-key-digit-8"));
    await fireEvent.press(getByTestId("math-slot-den"));
    await fireEvent.press(getByTestId("math-key-digit-8"));
    await fireEvent.press(getByTestId("math-slot-before"));
    expect(getByTestId("math-slot-before-caret")).toBeTruthy();
    await fireEvent.press(getByTestId("math-key-backspace"));
    expect(latest).toBe("$\\frac{}{8}$");
  });

  it("inserts at the tapped end of the draft, not the start", async () => {
    let latest = "$|5|99$";
    const { getByTestId, queryByTestId } = await render(
      <DraftHarness input="$|5|99$" onInput={(text) => { latest = text; }}>
        <ChatComposer {...baseProps} />
      </DraftHarness>,
    );
    await openMathKeyboard();
    expect(getByTestId("math-slot-before-caret")).toBeTruthy();
    expect(queryByTestId("math-slot-after-caret")).toBeNull();
    await fireEvent.press(getByTestId("math-slot-after"));
    expect(queryByTestId("math-slot-before-caret")).toBeNull();
    expect(getByTestId("math-slot-after-caret")).toBeTruthy();
    await fireEvent.press(getByTestId("math-key-digit-7"));
    expect(latest).toBe("$|5|997$");
  });

  it("the back arrow keeps the visual fraction and parks the caret after it", async () => {
    let latest = "";
    const { getByTestId, queryByTestId } = await render(
      <DraftHarness onInput={(text) => { latest = text; }}>
        <ChatComposer {...baseProps} />
      </DraftHarness>,
    );
    await openMathKeyboard();
    await fireEvent.press(getByTestId("math-key-frac"));
    await fireEvent.press(getByTestId("math-key-digit-9"));
    expect(getByTestId("math-slot-num-caret-end")).toBeTruthy();
    await fireEvent.press(getByTestId("math-keyboard-back"));
    expect(getByTestId("math-draft-preview")).toBeTruthy();
    expect(getByTestId("math-frac")).toBeTruthy();
    expect(queryByTestId("math-key-frac")).toBeNull();
    expect(queryByTestId("math-slot-num-caret-end")).toBeNull();
    expect(getByTestId("math-slot-after-caret")).toBeTruthy();
    await fireEvent.press(getByTestId("math-slot-before"));
    expect(getByTestId("math-slot-before-caret")).toBeTruthy();
    const before = latest;
    const denTyped = before.replace("}{}", "}{g}");
    await fireEvent.changeText(getByTestId("chat-composer-input"), denTyped);
    expect(latest.startsWith("g")).toBe(true);
    expect(latest).toContain("\\frac{9}{}");
    expect(latest).not.toContain("\\frac{9}{g}");
  });

  it("hides the bar when toggled off", async () => {
    const { getByTestId, queryByTestId } = await render(<ChatComposer {...baseProps} />);
    await openMathKeyboard();
    expect(getByTestId("math-key-frac")).toBeTruthy();
    await fireEvent.press(getByTestId("math-keyboard-back"));
    expect(queryByTestId("math-key-frac")).toBeNull();
  });

  it("does not offer the math scanner just because the composer focused", async () => {
    (Clipboard.getStringAsync as jest.Mock).mockResolvedValue("");
    (Clipboard.hasImageAsync as jest.Mock).mockResolvedValue(true);
    const { getByTestId, queryByText } = await render(
      <ChatComposer {...baseProps} onOpenMathScanner={jest.fn()} />,
    );
    fireEvent(getByTestId("chat-composer-input"), "focus");
    await waitFor(() => {
      expect(queryByText("chat.math_paste_scan_hint")).toBeNull();
    });
  });

  it("does not show a token count under a long draft", async () => {
    const { queryByText } = await render(
      <DraftHarness input={"a".repeat(400)}>
        <ChatComposer {...baseProps} />
      </DraftHarness>,
    );
    expect(queryByText(/tokens/i)).toBeNull();
  });

  it("opens the scanner from its icon in the composer", async () => {
    const onOpenMathScanner = jest.fn();
    const { getByTestId } = await render(
      <ChatComposer {...baseProps} onOpenMathScanner={onOpenMathScanner} />,
    );
    fireEvent.press(getByTestId("composer-scan"));
    expect(onOpenMathScanner).toHaveBeenCalledTimes(1);
    // A 36 pt control keeps the 44 pt touch target through its slop.
    expect(getByTestId("composer-scan").props.hitSlop).toBeTruthy();
  });

  // The owner, 2026-12-23: the scanner stays while the user types; Send comes in beside it.
  it("keeps the scanner beside Send once there is something typed", async () => {
    const { getByTestId } = await render(
      <DraftHarness input="hello">
        <ChatComposer {...baseProps} onOpenMathScanner={jest.fn()} />
      </DraftHarness>,
    );
    expect(getByTestId("composer-scan")).toBeTruthy();
    expect(getByTestId("composer-send")).toBeTruthy();
  });

  it("holds the scanner while a file is being picked, as the + is held", async () => {
    const { getByTestId } = await render(
      <ChatComposer {...baseProps} attachPicking onOpenMathScanner={jest.fn()} />,
    );
    expect(getByTestId("composer-scan").props.accessibilityState).toMatchObject({ disabled: true });
  });

  // The owner, 2026-12-27: a take shows only its wave, the ✕ and Send.
  it("hides the scanner during a mic take, until its words have landed", async () => {
    const element = (take: object) => (
      <ChatComposer {...baseProps} voiceAvailable onVoicePress={jest.fn()} onOpenMathScanner={jest.fn()} {...take} />
    );
    const view = await render(element({ voiceRecording: true }));
    expect(view.queryByTestId("composer-scan")).toBeNull();
    expect(view.getByTestId("composer-send")).toBeTruthy();
    await view.rerender(element({ voiceTranscribing: true }));
    expect(view.queryByTestId("composer-scan")).toBeNull();
    await view.rerender(element({}));
    expect(view.getByTestId("composer-scan")).toBeTruthy();
  });

  it("draws no composer during a live talk call and brings it back, draft kept", async () => {
    const element = (liveTalkActive: boolean) => (
      <DraftHarness>
        <ChatComposer {...baseProps} onOpenMathScanner={jest.fn()} liveTalkActive={liveTalkActive} />
      </DraftHarness>
    );
    const view = await render(element(false));
    await fireEvent.changeText(view.getByTestId("chat-composer-input"), "half a thought");

    await view.rerender(element(true));
    expect(view.queryByTestId("chat-composer")).toBeNull();
    expect(view.queryByTestId("chat-composer-input")).toBeNull();
    expect(view.queryByLabelText("chat.attach_a11y")).toBeNull();
    expect(view.queryByTestId("composer-scan")).toBeNull();

    await view.rerender(element(false));
    expect(view.getByTestId("chat-composer-input").props.value).toBe("half a thought");
    expect(view.getByLabelText("chat.attach_a11y")).toBeTruthy();
  });
});

describe("ChatComposer at a larger text size", () => {
  it.each([
    [1.5, 36, 0],
    [2, 48, 0],
  ])("sizes one line to the scaled text at %sx", async (scale, line, spaceBelow) => {
    windowFontScale = scale;
    const { getByTestId } = await render(<ChatComposer {...baseProps} />);

    expect(getByTestId("chat-composer-input")).toHaveStyle({ height: line });
    expect(getByTestId("chat-composer-field")).toHaveStyle({ paddingBottom: spaceBelow });
  });

  it("grows by a scaled line per Return", async () => {
    windowFontScale = 1.5;
    const { getByTestId } = await render(
      <DraftHarness input={"First line\nSecond line"}>
        <ChatComposer {...baseProps} />
      </DraftHarness>,
    );

    expect(getByTestId("chat-composer-input")).toHaveStyle({ height: 72 });
    expect(getByTestId("composer-input-row")).toHaveStyle({ alignItems: "flex-end" });
  });

  it("wraps sooner than at the default size", async () => {
    windowFontScale = 1.5;
    const { getByTestId } = await render(
      <DraftHarness input={"a".repeat(20)}>
        <ChatComposer {...baseProps} />
      </DraftHarness>,
    );
    expect(getByTestId("chat-composer-input")).toHaveStyle({ height: 36 });

    await fireEvent(getByTestId("chat-composer-input"), "layout", {
      nativeEvent: { layout: { x: 0, y: 0, width: 200, height: 44 } },
    });

    // Twenty glyphs fit 200 pt at the default size; at 1.5x they take two lines.
    expect(getByTestId("chat-composer-input")).toHaveStyle({ height: 72 });
  });

  it("moves the thread up when one line is taller than the buttons", async () => {
    windowFontScale = 2;
    const onInputFrameExtraChange = jest.fn();
    await render(
      <ChatComposer {...baseProps} onInputFrameExtraChange={onInputFrameExtraChange} />,
    );

    expect(onInputFrameExtraChange).toHaveBeenLastCalledWith(12);
  });
});

/** The chat's clear of the open draft on a send (useChatSend), as the screen does it. */
function SendClear() {
  const { setInput } = useComposerDraftApi();
  return <Pressable testID="send-clear" onPress={() => setInput("")} />;
}

// Review of #3154: the field's focus and the pad's keys end the send's echo filter; nothing
// tested that wiring, and a pad key that was a whole word of the sent message vanished.
describe("the first key after a send", () => {
  let now: jest.SpyInstance<number, []>;
  beforeEach(() => { now = jest.spyOn(Date, "now").mockReturnValue(50_000); });
  afterEach(() => now.mockRestore());

  const renderComposer = () =>
    render(
      <DraftHarness input="">
        <SendClear />
        <ChatComposer {...baseProps} />
      </DraftHarness>,
    );

  it("keeps a letter typed once the field is focused again", async () => {
    const view = await renderComposer();
    const input = () => view.getByTestId("chat-composer-input");
    await fireEvent.changeText(input(), "I mean it");
    await fireEvent.press(view.getByTestId("send-clear"));
    await fireEvent(input(), "focus");
    now.mockReturnValue(50_000 + SEND_ECHO_MS / 2);
    await fireEvent.changeText(input(), "I");
    expect(input().props.value).toBe("I");
  });

  it("keeps a pad key pressed right after a send with the pad open", async () => {
    const view = await renderComposer();
    const input = () => view.getByTestId("chat-composer-input");
    // The pad writes its maths as $…$: the key's draft is a whole word of the sent message.
    await fireEvent.changeText(input(), "$1$ apple");
    await openMathKeyboard();
    await fireEvent.press(view.getByTestId("send-clear"));
    now.mockReturnValue(50_000 + SEND_ECHO_MS / 2);
    await fireEvent.press(view.getByTestId("math-key-digit-1"));
    expect(input().props.value).toBe("$1$");
  });
});

// Review of #3154: the measuring copy kept its last height through a clear, so the next
// draft as tall as the last one measured nothing and fell back to the glyph estimate.
it("measures the next draft afresh after a send, even at the last one's height", async () => {
  const view = await render(
    <DraftHarness input="">
      <SendClear />
      <ChatComposer {...baseProps} />
    </DraftHarness>,
  );
  const input = () => view.getByTestId("chat-composer-input");
  await fireEvent(input(), "layout", { nativeEvent: { layout: { x: 0, y: 0, width: 280, height: 24 } } });
  const measure = (height: number) =>
    fireEvent(view.getByTestId("composer-text-measure"), "layout", {
      nativeEvent: { layout: { x: 0, y: 0, width: 280, height } },
    });
  // A short draft the measure says wraps to two lines (a wide glyph, say).
  await fireEvent.changeText(input(), "Hi");
  const oneLine = input().props.style;
  await measure(48);
  const twoLines = JSON.stringify(input().props.style);
  expect(twoLines).not.toBe(JSON.stringify(oneLine));
  await fireEvent.press(view.getByTestId("send-clear"));
  await fireEvent.changeText(input(), "Yo");
  await measure(48);
  expect(JSON.stringify(input().props.style)).toBe(twoLines);
});

// Review of #3154: the maths pad opens the full-height editor too, on an empty draft.
it("lets the full-height editor scroll when the maths pad opens it on an empty draft", async () => {
  const view = await render(
    <DraftHarness input="">
      <ChatComposer {...baseProps} />
    </DraftHarness>,
  );
  await openMathKeyboard();
  expect(view.getByTestId("chat-composer-input").props.scrollEnabled).toBe(true);
});
