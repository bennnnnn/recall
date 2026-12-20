import type { LayoutChangeEvent } from "react-native";
import { act, renderHook } from "@testing-library/react-native";

import { fakeAndroidBack } from "@/components/__tests__/support/androidBack";
import { useComposerFieldLayout } from "@/features/chat/hooks/useComposerFieldLayout";

const fieldLayout = (width: number) =>
  ({ nativeEvent: { layout: { x: 0, y: 0, width, height: 24 } } }) as LayoutChangeEvent;

const DRAFT = "Plan a weekend in Lisbon";

describe("useComposerFieldLayout", () => {
  it("does not render for a measure that changes neither the line count nor the field", async () => {
    let renders = 0;
    const { result } = await renderHook(() => {
      renders += 1;
      return useComposerFieldLayout({ input: DRAFT, draftRevision: 0, fontScale: 1 });
    });
    await act(() => result.current.onInputLayout(fieldLayout(280)));
    await act(() => result.current.onTextMeasure({ height: 24 }));
    const measured = renders;

    // The next letter stays on the same line.
    await act(() => result.current.onTextMeasure({ height: 24 }));
    expect(renders).toBe(measured);

    // Another line does change the field.
    await act(() => result.current.onTextMeasure({ height: 48 }));
    expect(renders).toBe(measured + 1);
    expect(result.current.fieldHeight).toBe(60);
  });

  // Review of 2026-12-20: the measured height outlived its draft, so the first letter of the
  // next message, or of another chat's draft, drew in the last draft's six-line field.
  it.each([
    ["the draft was sent", { input: "", draftRevision: 0 }],
    ["the chat switched", { input: "Hi there friend", draftRevision: 1 }],
  ])("never sizes a new draft by the last one's measure after %s", async (_label, between) => {
    const { result, rerender } = await renderHook(
      (props: { input: string; draftRevision: number }) =>
        useComposerFieldLayout({ ...props, fontScale: 1 }),
      { initialProps: { input: "a\nb\nc\nd\ne\nf", draftRevision: 0 } },
    );
    await act(() => result.current.onInputLayout(fieldLayout(280)));
    await act(() => result.current.onTextMeasure({ height: 144 }));
    const tall = result.current.fieldHeight;
    await rerender(between);
    await rerender({ input: "H", draftRevision: between.draftRevision });
    expect(result.current.fieldHeight).toBeLessThan(tall);
    expect(result.current.fieldOverflows).toBe(false);
  });

  it("measures a new draft afresh, so one as tall as the last is still measured", async () => {
    const { result, rerender } = await renderHook(
      (props: { input: string; draftRevision: number }) =>
        useComposerFieldLayout({ ...props, fontScale: 1 }),
      { initialProps: { input: DRAFT, draftRevision: 0 } },
    );
    const first = result.current.measureKey;
    await rerender({ input: "", draftRevision: 0 });
    const empty = result.current.measureKey;
    await rerender({ input: DRAFT, draftRevision: 1 });
    expect(new Set([first, empty, result.current.measureKey]).size).toBe(3);
  });

  it("reports the extra height a Return line adds, for the thread to clear", async () => {
    const onInputFrameExtraChange = jest.fn();
    await renderHook(() =>
      useComposerFieldLayout({
        input: "First line\nSecond line",
        draftRevision: 0,
        fontScale: 1,
        onInputFrameExtraChange,
      }),
    );
    // One Return adds a line; the one row is in COMPOSER_HEIGHT.
    expect(onInputFrameExtraChange).toHaveBeenLastCalledWith(24);
  });

  it("moves the thread by the button row too when a Return drops the buttons under the field", async () => {
    const onInputFrameExtraChange = jest.fn();
    await renderHook(() =>
      useComposerFieldLayout({
        input: "First line\nSecond line",
        draftRevision: 0,
        fontScale: 1,
        buttonRowBelow: true,
        onInputFrameExtraChange,
      }),
    );
    expect(onInputFrameExtraChange).toHaveBeenLastCalledWith(24 + 36);
  });

  it("reports nothing extra for one line, so an empty composer adds no padding of its own", async () => {
    const onInputFrameExtraChange = jest.fn();
    await renderHook(() =>
      useComposerFieldLayout({ input: "", draftRevision: 0, fontScale: 1, onInputFrameExtraChange }),
    );
    expect(onInputFrameExtraChange).toHaveBeenLastCalledWith(0);
  });

  it("folds the full-height editor on Android Back, and lets the next Back leave the chat", async () => {
    const back = fakeAndroidBack();
    const { result } = await renderHook(() =>
      useComposerFieldLayout({ input: DRAFT, draftRevision: 0, fontScale: 1 }),
    );
    await act(() => result.current.toggleExpanded());
    expect(result.current.composerExpanded).toBe(true);

    let handled = false;
    await act(() => {
      handled = back.press();
    });

    expect(handled).toBe(true);
    expect(result.current.composerExpanded).toBe(false);
    expect(back.press()).toBe(false);
    jest.restoreAllMocks();
  });
});
