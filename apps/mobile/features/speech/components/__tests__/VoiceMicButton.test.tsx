import { fireEvent, render } from "@testing-library/react-native";

import { VoiceMicButton } from "@/features/speech/components/VoiceMicButton";

describe("VoiceMicButton", () => {
  // During a take Send stands in the mic's row (owner, 2026-12-05): the mic only starts one.
  it("is the mic, which starts a take", async () => {
    const onPress = jest.fn();
    const { getByLabelText, getByTestId } = await render(<VoiceMicButton size={36} onPress={onPress} hitSlop={{ top: 8, bottom: 8, left: 0, right: 8 }} />);
    const button = getByLabelText("chat.voice_a11y");
    expect(button.props.accessibilityHint).toBe("chat.voice_start_hint");
    // The row's slop reaches the button: none toward the scanner on its left.
    expect(button.props.hitSlop).toEqual({ top: 8, bottom: 8, left: 0, right: 8 });
    expect(getByTestId("voice-mic-icon").props.name).toBe("mic");
    fireEvent.press(button);
    expect(onPress).toHaveBeenCalledTimes(1);
  });
});
