import { act, fireEvent, render, within } from "@testing-library/react-native";
import {
  Keyboard,
  Platform,
  StyleSheet,
  Text,
  type EmitterSubscription,
  type KeyboardEvent,
} from "react-native";

import { fakeAndroidBack } from "@/components/__tests__/support/androidBack";
import { Layer } from "@/lib/theme/layer";
import { Space } from "@/lib/theme/space";

import { floatingSheetBottomMargin, Sheet, SheetCover } from "../Sheet";

/** A stand-in keyboard subscription: the sheet only ever removes it. */
function fakeSubscription(): EmitterSubscription {
  return { remove: jest.fn() } as Partial<EmitterSubscription> as EmitterSubscription;
}

// A home indicator's inset, which a test sets to none (an SE).
const mockInsets = { top: 0, bottom: 34, left: 0, right: 0 };
jest.mock("react-native-safe-area-context", () => ({
  useSafeAreaInsets: () => ({ ...mockInsets }),
}));

jest.mock("@/lib/theme/reduceMotion", () => ({
  useReduceMotion: () => false,
}));

describe("Sheet", () => {
  afterEach(() => {
    jest.restoreAllMocks();
  });

  it("keeps room under its last row on a phone with no home indicator", async () => {
    mockInsets.bottom = 0;
    try {
      const { getByTestId } = await render(
        <Sheet visible onClose={jest.fn()}>
          <Text>body</Text>
        </Sheet>,
      );
      expect(getByTestId("app-sheet-dialog")).toHaveStyle({ paddingBottom: Space.sm });
    } finally {
      mockInsets.bottom = 34;
    }
    const { getByTestId } = await render(
      <Sheet visible onClose={jest.fn()}>
        <Text>body</Text>
      </Sheet>,
    );
    expect(getByTestId("app-sheet-dialog")).toHaveStyle({ paddingBottom: 34 });
  });

  it("renders its children when visible", async () => {
    const { getByText } = await render(
      <Sheet visible onClose={jest.fn()}>
        <Text>sheet body</Text>
      </Sheet>,
    );

    expect(getByText("sheet body")).toBeOnTheScreen();
  });

  it("calls onClose when the scrim is pressed (backdropDismiss default true)", async () => {
    const onClose = jest.fn();
    const { getByTestId } = await render(
      <Sheet visible onClose={onClose}>
        <Text>body</Text>
      </Sheet>,
    );

    await fireEvent.press(getByTestId("app-sheet-backdrop"));

    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("does not dismiss on scrim press when backdropDismiss is false", async () => {
    const onClose = jest.fn();
    const { getByTestId } = await render(
      <Sheet visible onClose={onClose} backdropDismiss={false}>
        <Text>body</Text>
      </Sheet>,
    );

    await fireEvent.press(
      getByTestId("app-sheet-backdrop", { includeHiddenElements: true }),
    );

    expect(onClose).not.toHaveBeenCalled();
  });

  it("renders the grabber handle for the bottom variant by default", async () => {
    const { queryByTestId } = await render(
      <Sheet visible onClose={jest.fn()}>
        <Text>body</Text>
      </Sheet>,
    );

    expect(queryByTestId("app-sheet-handle")).not.toBeNull();
  });

  it("omits the handle for the center variant", async () => {
    const { queryByTestId } = await render(
      <Sheet visible onClose={jest.fn()} variant="center">
        <Text>body</Text>
      </Sheet>,
    );

    expect(queryByTestId("app-sheet-handle")).toBeNull();
  });

  it("omits the handle when withHandle is false", async () => {
    const { queryByTestId } = await render(
      <Sheet visible onClose={jest.fn()} withHandle={false}>
        <Text>body</Text>
      </Sheet>,
    );

    expect(queryByTestId("app-sheet-handle")).toBeNull();
  });

  it("ends a floating sheet above the composer instead of under it", async () => {
    const composerClearance = 96;
    const safeOnly = floatingSheetBottomMargin({ safeAreaBottom: 34 });
    expect(safeOnly).toBeLessThan(composerClearance);

    const margin = floatingSheetBottomMargin({
      safeAreaBottom: 34,
      bottomOffset: composerClearance,
    });
    expect(margin).toBeGreaterThanOrEqual(composerClearance);
    expect(margin).toBe(composerClearance + Space.sm);

    const { getByTestId, getByText } = await render(
      <Sheet visible embedded floating bottomOffset={composerClearance} onClose={jest.fn()}>
        <Text>File</Text>
      </Sheet>,
    );

    expect(getByText("File")).toBeOnTheScreen();
    const panel = StyleSheet.flatten(getByTestId("app-sheet-dialog").props.style);
    expect(panel.marginBottom).toBeGreaterThanOrEqual(composerClearance);
    const host = StyleSheet.flatten(getByTestId("app-sheet-embedded").props.style);
    expect(host.zIndex).toBe(Layer.sheet);
  });

  it("renders floating sheets with a handle still visible", async () => {
    const { getByText, queryByTestId } = await render(
      <Sheet visible onClose={jest.fn()} floating>
        <Text>floating body</Text>
      </Sheet>,
    );

    expect(getByText("floating body")).toBeOnTheScreen();
    expect(queryByTestId("app-sheet-handle")).not.toBeNull();
  });

  it("BUG FIX regression: lifts the bottom sheet above the keyboard (Android Modal)", async () => {
    const showEvent = Platform.OS === "ios" ? "keyboardWillShow" : "keyboardDidShow";
    let showHandler: ((e: KeyboardEvent) => void) | undefined;
    jest.spyOn(Keyboard, "addListener").mockImplementation((event, handler) => {
      if (event === showEvent) {
        showHandler = handler as (e: KeyboardEvent) => void;
      }
      return fakeSubscription();
    });

    const { getByTestId } = await render(
      <Sheet visible onClose={jest.fn()} keyboardAvoiding>
        <Text>new list</Text>
      </Sheet>,
    );

    expect(getByTestId("app-sheet-keyboard-host")).toHaveStyle({ paddingBottom: 0 });

    await act(async () => {
      showHandler?.({
        endCoordinates: { height: 320, screenX: 0, screenY: 0, width: 0 },
      } as KeyboardEvent);
    });

    expect(getByTestId("app-sheet-keyboard-host")).toHaveStyle({ paddingBottom: 320 });
  });

  it("BUG FIX regression: clamps tall keyboard sheets so content can scroll", async () => {
    const showEvent = Platform.OS === "ios" ? "keyboardWillShow" : "keyboardDidShow";
    let showHandler: ((e: KeyboardEvent) => void) | undefined;
    jest.spyOn(Keyboard, "addListener").mockImplementation((event, handler) => {
      if (event === showEvent) {
        showHandler = handler as (e: KeyboardEvent) => void;
      }
      return fakeSubscription();
    });

    const { getByText, getByTestId } = await render(
      <Sheet visible onClose={jest.fn()} keyboardAvoiding>
        <Text>reminder body</Text>
      </Sheet>,
    );

    await act(async () => {
      showHandler?.({
        endCoordinates: { height: 400, screenX: 0, screenY: 0, width: 0 },
      } as KeyboardEvent);
    });

    expect(getByText("reminder body")).toBeOnTheScreen();
    // Host still lifts by the keyboard height (reminder / calendar sheet).
    expect(getByTestId("app-sheet-keyboard-host")).toHaveStyle({ paddingBottom: 400 });
  });

  // The dislike sheet's note and Submit on a 375 pt phone: the footer sits outside the body's
  // scroll, so the panel's clamp above the keyboard shrinks the body, never the footer.
  it("keeps a footer out of the body's scroll, under it", async () => {
    const { getByText, getByTestId } = await render(
      <Sheet visible onClose={jest.fn()} keyboardAvoiding footer={<Text>send row</Text>}>
        <Text>sheet body</Text>
      </Sheet>,
    );
    const scroll = getByTestId("app-sheet-scroll");
    expect(within(scroll).getByText("sheet body")).toBeOnTheScreen();
    expect(within(scroll).queryByText("send row")).toBeNull();
    expect(getByText("send row")).toBeOnTheScreen();
  });

  describe("on Android, edge to edge", () => {
    /** The test's safe-area mock: the navigation bar a window draws under. */
    const NAV_BAR = 34;
    const handlers = new Map<string, (e?: KeyboardEvent) => void>();
    const keyboard = (event: "keyboardDidShow" | "keyboardDidHide", height = 0) =>
      act(async () => {
        handlers.get(event)?.({
          endCoordinates: { height, screenX: 0, screenY: 0, width: 0 },
        } as KeyboardEvent);
      });

    beforeEach(() => {
      jest.replaceProperty(Platform, "OS", "android");
      handlers.clear();
      jest.spyOn(Keyboard, "addListener").mockImplementation((event, handler) => {
        handlers.set(event, handler as (e?: KeyboardEvent) => void);
        return fakeSubscription();
      });
    });

    it("lifts a Modal sheet by the keyboard and the navigation bar it measures above", async () => {
      const { getByTestId } = await render(
        <Sheet visible onClose={jest.fn()} keyboardAvoiding>
          <Text>rename</Text>
        </Sheet>,
      );
      expect(getByTestId("app-sheet-keyboard-host")).toHaveStyle({ paddingBottom: 0 });

      await keyboard("keyboardDidShow", 300);
      expect(getByTestId("app-sheet-keyboard-host")).toHaveStyle({ paddingBottom: 300 + NAV_BAR });

      await keyboard("keyboardDidHide");
      expect(getByTestId("app-sheet-keyboard-host")).toHaveStyle({ paddingBottom: 0 });
    });

    it("lifts an embedded sheet too: the window no longer resizes for the keyboard", async () => {
      const { getByTestId } = await render(
        <Sheet visible embedded onClose={jest.fn()} keyboardAvoiding>
          <Text>to-do</Text>
        </Sheet>,
      );

      await keyboard("keyboardDidShow", 300);
      expect(getByTestId("app-sheet-keyboard-host")).toHaveStyle({ paddingBottom: 300 + NAV_BAR });
    });

    it("lifts a sheet opened while the keyboard is already up", async () => {
      jest.spyOn(Keyboard, "metrics").mockReturnValue({ height: 300, screenX: 0, screenY: 0, width: 0 });
      const { getByTestId } = await render(
        <Sheet visible onClose={jest.fn()} keyboardAvoiding>
          <Text>memory</Text>
        </Sheet>,
      );

      expect(getByTestId("app-sheet-keyboard-host")).toHaveStyle({ paddingBottom: 300 + NAV_BAR });
    });

    it("keeps a floating keyboard, which covers no bottom edge, from lifting the sheet", async () => {
      const { getByTestId } = await render(
        <Sheet visible onClose={jest.fn()} keyboardAvoiding>
          <Text>rename</Text>
        </Sheet>,
      );

      await keyboard("keyboardDidShow", -NAV_BAR);
      expect(getByTestId("app-sheet-keyboard-host")).toHaveStyle({ paddingBottom: 0 });
    });
  });

  it("exposes dialog semantics and a localized scrim label", async () => {
    const { getByTestId, getByLabelText } = await render(
      <Sheet visible onClose={jest.fn()}>
        <Text>body</Text>
      </Sheet>,
    );

    expect(getByTestId("app-sheet-dialog").props.role).toBe("dialog");
    expect(getByTestId("app-sheet-dialog").props.accessibilityViewIsModal).toBe(true);
    expect(getByLabelText("common.close")).toBeTruthy();
  });

  it("always wires hardware back; no-ops when backdropDismiss is false", async () => {
    const dismissed = jest.fn();
    const blocked = jest.fn();
    const open = await render(
      <Sheet visible onClose={dismissed}>
        <Text>open</Text>
      </Sheet>,
    );
    await fireEvent(open.getByTestId("app-sheet-modal"), "requestClose");
    expect(dismissed).toHaveBeenCalledTimes(1);
    await open.unmount();

    const locked = await render(
      <Sheet visible onClose={blocked} backdropDismiss={false}>
        <Text>locked</Text>
      </Sheet>,
    );
    await fireEvent(locked.getByTestId("app-sheet-modal"), "requestClose");
    expect(blocked).not.toHaveBeenCalled();
  });

  it("closes an embedded sheet on Android Back instead of letting Back leave the screen", async () => {
    // No Modal hears Back for a sheet drawn in the screen (the + sheet over the composer).
    const back = fakeAndroidBack();
    const dismissed = jest.fn();
    const view = await render(
      <Sheet visible embedded onClose={dismissed}>
        <Text>attach</Text>
      </Sheet>,
    );
    expect(back.press()).toBe(true);
    expect(dismissed).toHaveBeenCalledTimes(1);

    // A blocking one keeps Back, as its Modal would, and stays open.
    const blocked = jest.fn();
    await view.rerender(
      <Sheet visible embedded onClose={blocked} backdropDismiss={false}>
        <Text>attach</Text>
      </Sheet>,
    );
    expect(back.press()).toBe(true);
    expect(blocked).not.toHaveBeenCalled();

    // A closed one is not listening.
    await view.rerender(
      <Sheet visible={false} embedded onClose={dismissed}>
        <Text>attach</Text>
      </Sheet>,
    );
    expect(back.listening()).toBe(0);
    expect(back.press()).toBe(false);
  });

  // An embedded sheet is no window of its own: the page beside it stayed in reach of a screen
  // reader (the chat behind the attach sheet, 2026-11-08).
  it("keeps a screen reader in an embedded sheet: modal on iOS, the page beside it hidden", async () => {
    const page = (covered: boolean) => (
      <>
        <SheetCover covered={covered}>
          <Text>page</Text>
        </SheetCover>
        <Sheet visible={covered} embedded onClose={jest.fn()}>
          <Text>attach</Text>
        </Sheet>
      </>
    );
    const view = await render(page(false));
    expect(view.getByText("page")).toBeTruthy();
    // Kept as one native view whatever its state, so nothing under it is re-parented.
    const coverView = () => view.getByText("page", { includeHiddenElements: true }).parent!;
    expect(coverView().props.collapsable).toBe(false);
    const mounted = coverView();

    await view.rerender(page(true));
    expect(coverView()).toBe(mounted);
    expect(coverView().props.collapsable).toBe(false);
    expect(view.getByTestId("app-sheet-embedded").props.accessibilityViewIsModal).toBe(true);
    expect(view.queryByText("page")).toBeNull();
    const cover = view.getByText("page", { includeHiddenElements: true }).parent!;
    expect(cover.props).toEqual(
      expect.objectContaining({ accessibilityElementsHidden: true, importantForAccessibility: "no-hide-descendants" }),
    );
    expect(view.getByText("attach")).toBeTruthy();

    await view.rerender(page(false));
    expect(view.getByText("page")).toBeTruthy();
  });

  it("closes on VoiceOver's escape scrub only when it may be dismissed", async () => {
    const dismissed = jest.fn();
    const blocked = jest.fn();
    // A centred sheet is modal over its own scrim, so escape is the reader's only way out.
    const open = await render(
      <Sheet visible onClose={dismissed} variant="center">
        <Text>open</Text>
      </Sheet>,
    );
    await fireEvent(open.getByTestId("app-sheet-dialog"), "accessibilityEscape");
    expect(dismissed).toHaveBeenCalledTimes(1);
    await open.unmount();

    const locked = await render(
      <Sheet visible onClose={blocked} backdropDismiss={false}>
        <Text>locked</Text>
      </Sheet>,
    );
    expect(locked.getByTestId("app-sheet-dialog").props.onAccessibilityEscape).toBeUndefined();
    expect(blocked).not.toHaveBeenCalled();
  });
});
