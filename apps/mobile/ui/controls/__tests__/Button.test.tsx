import { act, fireEvent, render } from "@testing-library/react-native";
import { StyleSheet } from "react-native";

import { ACCENTS } from "@/lib/theme/accent";
import { setAccentSnapshot } from "@/lib/theme/accentRuntime";

import { Button } from "../Button";

jest.mock("@/ui/feedback/ActionShimmer", () => {
  const { Text: RNText } = jest.requireActual("react-native") as typeof import("react-native");
  return {
    ActionShimmer: ({ label }: { label: string }) => <RNText>{label}</RNText>,
  };
});

describe("Button", () => {
  it("shows a pending label, blocks duplicate presses, and reports busy", async () => {
    const onPress = jest.fn();
    const { getByRole, getByText } = await render(
      <Button title="Save" loading loadingLabel="Saving…" onPress={onPress} />,
    );

    const button = getByRole("button");
    expect(getByText("Saving…")).toBeOnTheScreen();
    expect(button.props.accessibilityState).toEqual({ disabled: true, busy: true });

    fireEvent.press(button);
    expect(onPress).not.toHaveBeenCalled();
  });

  it("exposes a destructive variant for confirmed dangerous actions", async () => {
    const onPress = jest.fn();
    const { getByRole } = await render(
      <Button title="Delete" variant="destructive" onPress={onPress} />,
    );
    fireEvent.press(getByRole("button"));
    expect(onPress).toHaveBeenCalledTimes(1);
  });

  it("is a pill in three heights", async () => {
    const view = await render(
      <>
        <Button title="Small" size="sm" onPress={jest.fn()} />
        <Button title="Medium" onPress={jest.fn()} />
        <Button title="Large" size="lg" onPress={jest.fn()} />
      </>,
    );
    expect(view.getByRole("button", { name: "Small" })).toHaveStyle({ minHeight: 36, borderRadius: 999 });
    expect(view.getByRole("button", { name: "Medium" })).toHaveStyle({ minHeight: 44 });
    expect(view.getByRole("button", { name: "Large" })).toHaveStyle({ minHeight: 52 });
  });

  it("puts the icon before the label", async () => {
    const view = await render(<Button title="Open To-do" icon="calendar" onPress={jest.fn()} />);
    const children = view.getByRole("button", { name: "Open To-do" }).children as { props: { name?: string } }[];
    expect(children).toHaveLength(2);
    expect(children[0]?.props.name).toBe("calendar");
  });

  it("has a media pill: white with black ink, for chrome over a photo", async () => {
    const { lightTheme } = jest.requireActual("@/lib/theme/colors") as typeof import("@/lib/theme/colors");
    const view = await render(<Button title="Share" variant="media" onPress={jest.fn()} />);
    expect(view.getByRole("button", { name: "Share" })).toHaveStyle({
      backgroundColor: lightTheme.onMedia,
      minHeight: 44,
      borderRadius: 999,
    });
    expect(view.getByText("Share")).toHaveStyle({ color: lightTheme.mediaScrim });
  });

  it("fills a bubble button with the user's own bubble tint, following their accent", async () => {
    const { getByRole, getByText } = await render(<Button title="Find my laptop" variant="bubble" onPress={() => undefined} />);
    const fill = () => StyleSheet.flatten(getByRole("button").props.style).backgroundColor;
    expect(fill()).toBe(ACCENTS.indigo.light.userBubble);
    await act(async () => setAccentSnapshot("orchid"));
    expect(fill()).toBe(ACCENTS.orchid.light.userBubble);
    expect(StyleSheet.flatten(getByText("Find my laptop").props.style).color).not.toBe(
      ACCENTS.orchid.light.userBubble,
    );
    await act(async () => setAccentSnapshot("indigo"));
  });
});
