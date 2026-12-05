import type { SharedValue } from "react-native-reanimated";
import { StyleSheet } from "react-native";
import { render } from "@testing-library/react-native";

import { VoiceComposerWaveform } from "@/features/speech/components/VoiceComposerWaveform";
import { lightTheme } from "@/lib/theme/colors";

jest.mock("react-native-reanimated", () => {
  const { View } = jest.requireActual("react-native");
  const linear = (t: number) => t;
  return {
    __esModule: true,
    default: { View },
    Easing: {
      linear,
      ease: linear,
      sin: linear,
      inOut: () => linear,
      out: () => linear,
      in: () => linear,
      cubic: linear,
    },
    useSharedValue: (init: number) => ({ value: init }),
    useAnimatedStyle: (fn: () => object) => fn(),
    useAnimatedReaction: () => undefined,
    withTiming: (v: number) => v,
    withRepeat: (v: number) => v,
  };
});

describe("VoiceComposerWaveform", () => {
  it("shows Transcribing… instead of a live listening wave", async () => {
    const { getByText, queryByText } = await render(
      <VoiceComposerWaveform recording={false} transcribing meterLevel={{ value: 0.2 } as SharedValue<number>} />,
    );
    expect(getByText("chat.voice_transcribing")).toBeOnTheScreen();
    expect(queryByText("chat.voice_listening")).toBeNull();
  });

  it("draws the bars in the accent, as the stop button beside them", async () => {
    const { getAllByTestId } = await render(
      <VoiceComposerWaveform recording meterLevel={{ value: 0.4 } as SharedValue<number>} transcribing={false} />,
    );
    const bars = getAllByTestId("voice-waveform-bar");
    expect(bars.length).toBeGreaterThan(0);
    expect(
      bars.every((node) => StyleSheet.flatten(node.props.style).backgroundColor === lightTheme.primary),
    ).toBe(true);
  });

  // Owner, 2026-12-05: the words squeezed or hid the wave; they reach the draft at the stop.
  it.each([
    ["listening", true, false, "chat.voice_listening"],
    ["transcribing", false, true, "chat.voice_transcribing"],
  ])("draws the whole row of bars and no words while %s", async (_phase, recording, transcribing, label) => {
    const { getAllByTestId, getByLabelText, queryByTestId } = await render(
      <VoiceComposerWaveform
        recording={recording}
        transcribing={transcribing}
        meterLevel={{ value: 0.2 } as SharedValue<number>}
      />,
    );
    expect(getAllByTestId("voice-waveform-bar")).toHaveLength(36);
    expect(queryByTestId("voice-live-words")).toBeNull();
    // A screen reader hears what the row is doing.
    expect(getByLabelText(label)).toBeOnTheScreen();
  });
});
