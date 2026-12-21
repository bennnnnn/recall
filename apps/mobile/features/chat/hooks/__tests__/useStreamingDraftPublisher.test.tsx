import React from "react";
import { act, render } from "@testing-library/react-native";
import { AppState } from "react-native";

import { useStreamingDraftPublisher } from "@/features/chat/hooks/useStreamingDraftPublisher";
import { publishStreamingDraft } from "@/features/chat/model/streamingDraftStore";
import { PICTURE_AWAKE_MAX_MS } from "@/hooks/usePictureAwake";
import { PictureScreenActive } from "@/features/images/model/pictureVisibility";
import { heldAwakeTags } from "@/lib/__tests__/support/screenAwake";

let emitAppState: (state: string) => void = () => {};

function Probe() {
  useStreamingDraftPublisher();
  return null;
}

function Screen({ focused }: { focused: boolean }) {
  return (
    <PictureScreenActive.Provider value={focused}>
      <Probe />
    </PictureScreenActive.Provider>
  );
}

// Audit of 2026-12-20: a picture the chat stream drew held the screen on with To-do or
// Settings over the chat, and with no time limit; the composer's picture did neither.
describe("useStreamingDraftPublisher keeps the screen on for a picture", () => {
  beforeEach(() => {
    jest.useFakeTimers();
    jest.clearAllMocks();
    jest.spyOn(AppState, "addEventListener").mockImplementation(((_type: string, handler: (state: string) => void) => {
      emitAppState = handler;
      return { remove: jest.fn() };
    }) as never);
  });
  afterEach(() => {
    act(() => publishStreamingDraft(null));
    jest.restoreAllMocks();
    jest.useRealTimers();
  });

  it("while the chat is in front, and not once another screen covers it", async () => {
    const view = await render(<Screen focused />);
    await act(async () => publishStreamingDraft({ content: "", status: "image_gen" }));
    expect(heldAwakeTags("picture:")).toHaveLength(1);

    await view.rerender(<Screen focused={false} />);
    expect(heldAwakeTags("picture:")).toHaveLength(0);
  });

  it("not while the app is in the background", async () => {
    await render(<Screen focused />);
    await act(async () => publishStreamingDraft({ content: "", status: "image_gen" }));
    await act(async () => emitAppState("background"));
    expect(heldAwakeTags("picture:")).toHaveLength(0);
  });

  it("never past the picture's time limit", async () => {
    await render(<Screen focused />);
    await act(async () => publishStreamingDraft({ content: "", status: "image_gen" }));
    await act(async () => { jest.advanceTimersByTime(PICTURE_AWAKE_MAX_MS); });
    expect(heldAwakeTags("picture:")).toHaveLength(0);
  });

  it("not for a reply that is only text", async () => {
    await render(<Screen focused />);
    await act(async () => publishStreamingDraft({ content: "Hello", status: "composing" }));
    expect(heldAwakeTags("picture:")).toHaveLength(0);
  });
});
