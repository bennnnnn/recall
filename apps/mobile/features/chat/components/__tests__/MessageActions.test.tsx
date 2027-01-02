import { act, fireEvent, render, within } from "@testing-library/react-native";
import * as Clipboard from "expo-clipboard";
import { Dimensions, StyleSheet } from "react-native";
import * as clipboard from "@/lib/clipboard";

import { AssistantActions, UserActions } from "@/features/chat/components/MessageActions";
import type { RateReply } from "@/features/chat/model/replyFeedback";
import type { Theme } from "@/lib/theme/colors";
import { Space } from "@/lib/theme/space";

jest.mock("@/ui/icons/Icon", () => {
  const { Text: MockText } = jest.requireActual("react-native") as typeof import("react-native");
  return { Icon: ({ name }: { name: string }) => <MockText testID={`icon-${name}`}>{name}</MockText> };
});
jest.mock("@/contexts/AuthContext", () => ({
  useAuthUserReader: () => () => null,
  useAuthToken: () => "token",
}));
jest.mock("@/contexts/profileReread", () => ({
  PLANS_PROFILE_STALE_MS: 0,
  useRereadProfile: () => jest.fn(),
}));
const mockToast = { success: jest.fn(), error: jest.fn(), info: jest.fn() };
jest.mock("@/contexts/actionFeedbackCore", () => ({
  useActionFeedbackOptional: () => mockToast,
}));
jest.mock("@/lib/haptics", () => ({
  notifySuccess: jest.fn(),
  notifyWarning: jest.fn(),
  selection: jest.fn(),
  tap: jest.fn(),
}));
let mockDiscard = true;
const mockConfirm = jest.fn(async (_options: unknown) => mockDiscard);
jest.mock("@/ui/overlay/dialogs", () => ({
  confirmDialog: (options: unknown) => mockConfirm(options),
}));
jest.mock("@/features/speech/model/pronunciation", () => ({
  readAloudIsCut: () => false,
  readReplyAloud: jest.fn(async () => ({ ok: true })),
  stopReadingAloud: jest.fn(),
}));

const theme = {
  primary: "#36f",
  textSecondary: "#666",
  danger: "#f00",
  success: "#0a0",
} as Theme;

const REPLY = "0193a4c2-7b1e-7cc0-8a55-2f0d6c1e9b10";
const hidden = { includeHiddenElements: true };

function reply(feedback: "up" | "down" | null, onFeedback: RateReply) {
  return render(
    <AssistantActions
      messageId={REPLY}
      markdown="The answer is 4."
      feedback={feedback}
      onFeedback={onFeedback}
      theme={theme}
    />,
  );
}

const REASONS = ["wrong", "no_answer", "unclear", "too_long", "unsafe", "other"];

beforeEach(() => {
  jest.clearAllMocks();
  mockDiscard = true;
});
afterEach(() => jest.restoreAllMocks());

// The owner, 2026-12-14: a slim row under a reply, each action still a full touch target.
describe("the action row's look", () => {
  it("draws each action at 34 pt, its hit slop reaching the touch minimum", async () => {
    const view = await reply(null, jest.fn(() => true));
    for (const label of ["common.copy", "chat.thumbs_up_a11y", "chat.thumbs_down_a11y"]) {
      const button = view.getByLabelText(label);
      expect(button).toHaveStyle({ width: 34, height: 34 });
      const slop = button.props.hitSlop as number;
      expect(34 + 2 * slop).toBeGreaterThanOrEqual(Space.minTouch);
    }
  });
});

describe("copying a message", () => {
  it.each([
    ["a reply", () => reply(null, jest.fn(() => true))],
    ["a sent message", () => render(<UserActions content="What is 2 + 2?" theme={theme} />)],
  ])("says Copied after copying %s, with no second haptic", async (_name, show) => {
    const view = await show();
    await fireEvent.press(view.getByLabelText("common.copy"));
    await act(async () => {
      await Promise.resolve();
    });
    expect(Clipboard.setStringAsync).toHaveBeenCalled();
    expect(mockToast.success).toHaveBeenCalledWith("common.copied", { haptic: false });
  });

  // Android 13+ shows its own clipboard popup: the app's toast was a second one (2026-12-10).
  it("leaves Copied to the system where it says so itself", async () => {
    jest.spyOn(clipboard, "systemConfirmsCopy").mockReturnValue(true);
    const view = await reply(null, jest.fn(() => true));
    await fireEvent.press(view.getByLabelText("common.copy"));
    await act(async () => {
      await Promise.resolve();
    });
    expect(Clipboard.setStringAsync).toHaveBeenCalled();
    expect(mockToast.success).not.toHaveBeenCalled();
  });
});

describe("rating a reply", () => {
  it("thanks a thumbs up, and says nothing when it is cleared", async () => {
    const rate = jest.fn(() => true);
    const view = await reply(null, rate);
    await fireEvent.press(view.getByLabelText("chat.thumbs_up_a11y"));
    expect(rate).toHaveBeenCalledWith(REPLY, "up");
    expect(mockToast.success).toHaveBeenCalledWith("chat.feedback_thanks", { haptic: false });

    mockToast.success.mockClear();
    await view.rerender(
      <AssistantActions messageId={REPLY} markdown="x" feedback="up" onFeedback={rate} theme={theme} />,
    );
    await fireEvent.press(view.getByLabelText("chat.thumbs_up_a11y"));
    expect(rate).toHaveBeenLastCalledWith(REPLY, null);
    expect(mockToast.success).not.toHaveBeenCalled();
  });

  it("thanks nobody and opens no sheet when the rating could not be sent", async () => {
    const view = await reply(null, jest.fn(() => false));
    await fireEvent.press(view.getByLabelText("chat.thumbs_up_a11y"));
    await fireEvent.press(view.getByLabelText("chat.thumbs_down_a11y"));
    expect(mockToast.success).not.toHaveBeenCalled();
    expect(view.queryByText("chat.feedback_reason_title", hidden)).toBeNull();
  });

  it("saves a thumbs down at once, then asks why", async () => {
    // The reader's text size at 1 (jest's window says 2): the note's five lines are 24 pt.
    jest.spyOn(Dimensions, "get").mockReturnValue({ width: 375, height: 812, scale: 3, fontScale: 1 });
    const rate = jest.fn(() => true);
    const view = await reply(null, rate);
    await fireEvent.press(view.getByLabelText("chat.thumbs_down_a11y"));
    expect(rate).toHaveBeenCalledWith(REPLY, "down");
    expect(mockToast.success).not.toHaveBeenCalled();
    // The title alone, a header, with no hint line under it.
    expect(view.getByRole("header", { name: "chat.feedback_reason_title" })).toBeTruthy();

    const rows = view.getAllByRole("checkbox");
    expect(rows.map((row) => row.props.accessibilityState.checked)).toEqual([
      false, false, false, false, false, false,
    ]);
    // Each reason wraps on a small phone and at large text rather than being cut.
    for (const reason of REASONS) {
      expect(view.getByText(`chat.feedback_reasons.${reason}`).props.numberOfLines).toBeUndefined();
    }
    expect(view.getByTestId("app-sheet-handle")).toBeTruthy();
    const noteStyle = StyleSheet.flatten(view.getByTestId("feedback-note").props.style);
    expect(view.getByTestId("app-sheet-dialog")).toHaveStyle({
      backgroundColor: noteStyle.backgroundColor,
    });
    expect(rows.map((row) => row.props.testID)).toEqual(
      REASONS.map((reason) => `feedback-reason-${reason}`),
    );
    const tree = JSON.stringify(view.toJSON());
    expect(tree.indexOf("chat.feedback_reason_title")).toBeLessThan(tree.indexOf("feedback-reason-wrong"));
    expect(tree.indexOf("feedback-note")).toBeLessThan(tree.indexOf("sheet-form-save"));
    expect(view.queryByText("common.cancel")).toBeNull();
    // The rows scroll; the note and Submit sit under the scroll, above the keyboard, the
    // note five lines at most (a long paste scrolls inside it).
    expect(view.getByTestId("app-sheet-keyboard-host")).toBeTruthy();
    const scroll = view.getByTestId("app-sheet-scroll");
    for (const reason of REASONS) {
      expect(within(scroll).getByTestId(`feedback-reason-${reason}`)).toBeTruthy();
    }
    expect(within(scroll).queryByTestId("feedback-note")).toBeNull();
    expect(within(scroll).queryByTestId("sheet-form-save")).toBeNull();
    expect(view.getByTestId("feedback-note")).toHaveStyle({ maxHeight: 5 * 24 + 24 + 2 });
    const submit = view.getByTestId("sheet-form-save");
    expect(submit.props.accessibilityState).toMatchObject({ disabled: true });
    await fireEvent.press(submit);
    expect(rate).toHaveBeenCalledTimes(1);

    await fireEvent.press(view.getByTestId("feedback-reason-too_long"));
    expect(view.getByTestId("feedback-reason-too_long").props.accessibilityState).toMatchObject({
      checked: true,
    });
    await fireEvent.press(view.getByTestId("sheet-form-save"));
    expect(rate).toHaveBeenLastCalledWith(REPLY, "down", { reasons: ["too_long"], note: "" });
    expect(mockToast.success).toHaveBeenCalledWith("chat.feedback_thanks");
    expect(view.queryByText("chat.feedback_reason_title")).toBeNull();
  });

  it("takes more than one reason, a second tap unpicks one, and sends those picked", async () => {
    const rate = jest.fn(() => true);
    const view = await reply(null, rate);
    await fireEvent.press(view.getByLabelText("chat.thumbs_down_a11y"));
    for (const reason of ["unsafe", "wrong", "unclear"]) {
      await fireEvent.press(view.getByTestId(`feedback-reason-${reason}`));
    }
    await fireEvent.press(view.getByTestId("feedback-reason-unclear"));
    const checked = view
      .getAllByRole("checkbox")
      .filter((row) => row.props.accessibilityState.checked)
      .map((row) => row.props.testID);
    expect(checked).toEqual(["feedback-reason-wrong", "feedback-reason-unsafe"]);
    await fireEvent.press(view.getByTestId("sheet-form-save"));
    // In the order shown.
    expect(rate).toHaveBeenLastCalledWith(REPLY, "down", { reasons: ["wrong", "unsafe"], note: "" });
  });

  it("submits Other without requiring a note", async () => {
    const rate = jest.fn(() => true);
    const view = await reply(null, rate);
    await fireEvent.press(view.getByLabelText("chat.thumbs_down_a11y"));
    await fireEvent.press(view.getByTestId("feedback-reason-other"));
    await fireEvent.press(view.getByTestId("sheet-form-save"));
    expect(rate).toHaveBeenLastCalledWith(REPLY, "down", { reasons: ["other"], note: "" });
  });

  it("sends a note alone once it has words, trimmed and capped at 500", async () => {
    const rate = jest.fn(() => true);
    const view = await reply(null, rate);
    await fireEvent.press(view.getByLabelText("chat.thumbs_down_a11y"));
    const note = view.getByTestId("feedback-note");
    expect(note.props.maxLength).toBe(500);
    expect(note.props.placeholder).toBe("chat.feedback_note_placeholder");
    await fireEvent.changeText(note, "   ");
    expect(view.getByTestId("sheet-form-save").props.accessibilityState).toMatchObject({
      disabled: true,
    });
    await fireEvent.changeText(note, "  It made up a date. ");
    await fireEvent.press(view.getByTestId("sheet-form-save"));
    expect(rate).toHaveBeenLastCalledWith(REPLY, "down", { reasons: [], note: "It made up a date." });
    expect(mockToast.success).toHaveBeenCalledWith("chat.feedback_thanks");
  });

  it("keeps the thumbs down, with no reason and no thanks, when the sheet is closed", async () => {
    const rate = jest.fn(() => true);
    const view = await reply(null, rate);
    await fireEvent.press(view.getByLabelText("chat.thumbs_down_a11y"));
    await fireEvent.press(view.getByTestId("app-sheet-backdrop"));
    expect(view.queryByText("chat.feedback_reason_title")).toBeNull();
    expect(rate).toHaveBeenCalledTimes(1);
    expect(rate).toHaveBeenCalledWith(REPLY, "down");
    expect(mockToast.success).not.toHaveBeenCalled();
  });

  it("asks before a closing throws a typed note away, and keeps the sheet if told to", async () => {
    const rate = jest.fn(() => true);
    const view = await reply(null, rate);
    await fireEvent.press(view.getByLabelText("chat.thumbs_down_a11y"));
    // Picked rows alone close at once.
    await fireEvent.press(view.getByTestId("feedback-reason-wrong"));
    await fireEvent.press(view.getByTestId("app-sheet-backdrop"));
    expect(mockConfirm).not.toHaveBeenCalled();
    expect(view.queryByText("chat.feedback_reason_title")).toBeNull();

    await fireEvent.press(view.getByLabelText("chat.thumbs_down_a11y"));
    await fireEvent.changeText(view.getByTestId("feedback-note"), "It made up a date");
    mockDiscard = false;
    await fireEvent.press(view.getByTestId("sheet-form-cancel"));
    expect(mockConfirm).toHaveBeenCalledWith(
      expect.objectContaining({ title: "common.discard_changes_title", destructive: true }),
    );
    expect(view.getByTestId("feedback-note").props.value).toBe("It made up a date");

    mockDiscard = true;
    await fireEvent.press(view.getByTestId("app-sheet-backdrop"));
    expect(view.queryByText("chat.feedback_reason_title")).toBeNull();
    expect(rate).toHaveBeenCalledTimes(2);
    expect(mockToast.success).not.toHaveBeenCalled();
  });

  it("clears a thumbs down, reason and all, without asking again", async () => {
    const rate = jest.fn(() => true);
    const view = await reply("down", rate);
    await fireEvent.press(view.getByLabelText("chat.thumbs_down_a11y"));
    expect(rate).toHaveBeenCalledWith(REPLY, null);
    expect(view.queryByText("chat.feedback_reason_title", hidden)).toBeNull();
    expect(mockToast.success).not.toHaveBeenCalled();
  });

  it("starts with nothing picked each time the sheet opens", async () => {
    const rate = jest.fn(() => true);
    const view = await reply(null, rate);
    await fireEvent.press(view.getByLabelText("chat.thumbs_down_a11y"));
    await fireEvent.press(view.getByTestId("feedback-reason-wrong"));
    await fireEvent.changeText(view.getByTestId("feedback-note"), "Old words");
    await fireEvent.press(view.getByTestId("app-sheet-backdrop"));
    await fireEvent.press(view.getByLabelText("chat.thumbs_down_a11y"));
    expect(view.getByTestId("feedback-reason-wrong").props.accessibilityState).toMatchObject({
      checked: false,
    });
    expect(view.getByTestId("feedback-note").props.value).toBe("");
  });
});

it("starts the first icon on the reply text's left edge (owner, 2026-12-24)", async () => {
  const view = await reply(null, jest.fn());
  // The 18 pt icon sits 8 pt into its 34 pt button: the row hangs out by that much.
  expect(view.getByTestId("reply-actions")).toHaveStyle({ marginLeft: -8 });
});
