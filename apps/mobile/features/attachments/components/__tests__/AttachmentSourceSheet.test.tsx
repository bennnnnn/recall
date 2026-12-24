import { fireEvent, render } from "@testing-library/react-native";
import { StyleSheet } from "react-native";

import { AttachmentSourceSheet } from "@/features/attachments/components/AttachmentSourceSheet";
import { Layer } from "@/lib/theme/layer";
import { Space } from "@/lib/theme/space";

jest.mock("@/lib/theme/reduceMotion", () => ({
  useReduceMotion: () => false,
}));

jest.mock("@/lib/haptics", () => ({
  tap: jest.fn(),
  selection: jest.fn(),
}));

describe("AttachmentSourceSheet", () => {
  it("offers the math keyboard, photo, and file: the scanner is the composer's icon", async () => {
    const onSelect = jest.fn();
    const { queryByText, getByText } = await render(
      <AttachmentSourceSheet visible onClose={jest.fn()} onSelect={onSelect} />,
    );

    expect(queryByText("chat.attach_generate_image")).toBeNull();
    expect(queryByText("chat.attach_library")).toBeNull();
    // The scanner's Other tab took the Camera row's place (owner, 2026-12-06).
    expect(queryByText("chat.attach_camera")).toBeNull();
    // The scanner moved to the composer's own icon (owner, 2026-12-23): no second entry here.
    expect(queryByText("chat.attach_solve_math_camera")).toBeNull();

    const picks = [
      ["chat.math_keyboard_show", "math_keyboard"],
      ["chat.attach_photo", "photo"],
      ["chat.attach_file", "file"],
    ] as const;
    for (const [label, source] of picks) {
      await fireEvent.press(getByText(label));
      expect(onSelect).toHaveBeenLastCalledWith(source);
    }
    expect(onSelect).toHaveBeenCalledTimes(picks.length);
  });

  it("sits on the bottom edge and stacks above the composer", async () => {
    const { getByTestId, getByText } = await render(
      <AttachmentSourceSheet visible onClose={jest.fn()} onSelect={jest.fn()} />,
    );

    expect(getByText("chat.attach_file")).toBeOnTheScreen();
    const panel = StyleSheet.flatten(getByTestId("app-sheet-dialog").props.style);
    // Safe-area margin only. A composer-sized lift leaves the bar visible under the sheet.
    expect(panel.marginBottom).toBe(Space.xs + Space.sm);
    const host = StyleSheet.flatten(getByTestId("app-sheet-embedded").props.style);
    expect(host.zIndex).toBeGreaterThan(Layer.composerExpanded);
  });
});
