import { act, fireEvent, render, screen } from "@testing-library/react-native";
import { Pressable, Text } from "react-native";

import { DrawerShell } from "@/features/chat/drawer/DrawerShell";
import { useDrawerOpen } from "@/contexts/DrawerContext";
import { closeDrawer, drawerClosed, isDrawerOpenGlobal, openDrawer } from "@/features/chat/drawer/drawer";
import { fakeAndroidBack } from "@/components/__tests__/support/androidBack";
import { useAndroidBack } from "@/ui/overlay/useAndroidBack";

jest.mock("@/lib/auth/session", () => ({ getSessionGeneration: () => 1 }));
jest.mock("@/features/chat/drawer/ConversationList", () => {
  const { Pressable: Row, Text: Label } = jest.requireActual("react-native");
  return {
    ConversationList: () => (
      <Row accessibilityRole="button" testID="drawer-row">
        <Label>Drawer row</Label>
      </Row>
    ),
  };
});

const screenRendered = jest.fn<void, []>();
const readerRendered = jest.fn<void, [boolean]>();

/** Stands in for the chat screen: it does not read the open state. */
function Screen() {
  screenRendered();
  return <OpenReader />;
}

/** Stands in for the composer or the header: it draws differently while the drawer is open. */
function OpenReader() {
  readerRendered(useDrawerOpen());
  return null;
}

const renders = () => ({
  screen: screenRendered.mock.calls.length,
  reader: readerRendered.mock.calls.length,
  readerSawOpen: readerRendered.mock.calls.at(-1)?.[0],
});

describe("DrawerShell", () => {
  beforeEach(() => {
    jest.clearAllMocks();
  });

  it("re-renders only the readers of the open state when the drawer opens or closes", async () => {
    await render(
      <DrawerShell>
        <Screen />
      </DrawerShell>,
    );
    expect(renders()).toEqual({ screen: 1, reader: 1, readerSawOpen: false });

    await act(async () => openDrawer());
    expect(renders()).toEqual({ screen: 1, reader: 2, readerSawOpen: true });

    await act(async () => closeDrawer());
    expect(renders()).toEqual({ screen: 1, reader: 3, readerSawOpen: false });
  });

  it("says the drawer closed once it closes, so a read it held back runs", async () => {
    await render(
      <DrawerShell>
        <Screen />
      </DrawerShell>,
    );
    const closed = jest.fn();
    const stop = drawerClosed.subscribe(closed);
    try {
      await act(async () => openDrawer());
      expect(closed).not.toHaveBeenCalled();
      await act(async () => closeDrawer());
      expect(closed).toHaveBeenCalledTimes(1);
    } finally {
      stop();
    }
  });

  it("lets a screen reader reach one side at a time and close the panel with escape", async () => {
    await render(
      <DrawerShell>
        <Pressable accessibilityRole="button">
          <Text>Send</Text>
        </Pressable>
      </DrawerShell>,
    );
    const reachable = () => screen.queryAllByRole("button").map((button) => button.props.accessibilityLabel ?? "row");
    // Closed: the panel sits off screen and its scrim is see-through; neither is read.
    expect(screen.queryByText("Drawer row")).toBeNull();
    expect(screen.getByText("Send")).toBeTruthy();
    expect(reachable()).toHaveLength(1);

    await act(async () => openDrawer());
    // Open: the chat behind the scrim is out of reach, the panel is modal.
    expect(screen.queryByText("Send")).toBeNull();
    expect(screen.getByText("Drawer row")).toBeTruthy();

    // VoiceOver's two-finger scrub closes it, like Android back.
    const panel = screen.getByTestId("drawer-row").parent!;
    let host = panel;
    while (host && typeof host.props.onAccessibilityEscape !== "function") host = host.parent!;
    await act(async () => fireEvent(host, "accessibilityEscape"));
    expect(screen.getByText("Send")).toBeTruthy();
    expect(screen.queryByText("Drawer row")).toBeNull();
  });

  it("closes on Android Back before the math pad it was opened over", async () => {
    const back = fakeAndroidBack();
    const closePad = jest.fn();
    /** Stands in for the composer's math pad, opened after the chat mounted and before the drawer. */
    function MathPad({ open }: { open: boolean }) {
      useAndroidBack(open, closePad);
      return null;
    }
    const view = await render(
      <DrawerShell>
        <MathPad open={false} />
      </DrawerShell>,
    );
    await view.rerender(
      <DrawerShell>
        <MathPad open />
      </DrawerShell>,
    );
    await act(async () => openDrawer());
    expect(isDrawerOpenGlobal()).toBe(true);

    await act(async () => {
      back.press();
    });
    expect(isDrawerOpenGlobal()).toBe(false);
    expect(closePad).not.toHaveBeenCalled();

    back.press();
    expect(closePad).toHaveBeenCalledTimes(1);
    jest.restoreAllMocks();
  });
});
