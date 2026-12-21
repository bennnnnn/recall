import { act, renderHook } from "@testing-library/react-native";
import type { GestureResponderEvent, NativeScrollEvent, NativeSyntheticEvent } from "react-native";

import { useChatScroll } from "@/features/chat/hooks/useChatScroll";
import { MOMENTUM_WAIT_MS } from "@/features/chat/hooks/useReaderDrag";
import type { Message } from "@/lib/api";
import { tap } from "@/lib/haptics";

/** The keyboard never moves in these tests. */
const NO_KEYBOARD_STEPS = { subscribe: () => () => {} };

jest.mock("@/lib/haptics", () => ({ tap: jest.fn() }));

/** A FlashList that reports `rows` of content in a `window`, scrolled to `offset`. */
function fakeList(rows: number) {
  const state = { rows, window: 600, offset: 0 };
  const scroller = { scrollToEnd: jest.fn() };
  const list = {
    getAbsoluteLastScrollOffset: () => state.offset,
    getChildContainerDimensions: () => ({ width: 390, height: state.rows }),
    getWindowSize: () => ({ width: 390, height: state.window }),
    getNativeScrollRef: () => scroller,
    scrollToEnd: jest.fn(),
    scrollToOffset: jest.fn(),
  };
  return { state, scroller, list };
}

function scrollEvent(offset: number, content: number, viewport = 600, velocity = 0) {
  return {
    nativeEvent: {
      contentOffset: { x: 0, y: offset },
      contentSize: { width: 390, height: content },
      layoutMeasurement: { width: 390, height: viewport },
      velocity: { x: 0, y: velocity },
    },
  } as NativeSyntheticEvent<NativeScrollEvent>;
}

type Props = { chatId: string | null; messagesLength: number; streamActive: boolean; lastMessage?: Message };

async function mountScroll(fake: ReturnType<typeof fakeList>, initial: Props) {
  const hook = await renderHook((props: Props) => useChatScroll({ ...props, windowHeight: 800, keyboardSteps: NO_KEYBOARD_STEPS }), {
    initialProps: initial,
  });
  (hook.result.current.listRef as { current: unknown }).current = fake.list;
  return hook;
}

beforeEach(() => jest.useFakeTimers());
afterEach(() => jest.useRealTimers());

describe("useChatScroll on an empty chat (the home)", () => {
  it("never pins: the greeting stays while the keyboard's spacer grows under it", async () => {
    // On the S23 the keyboard's spacer grew under the home frame by frame, the list
    // followed it to its end, and the greeting left the top until the keyboard settled.
    const listeners = new Set<(height: number) => void>();
    const keyboardSteps = {
      subscribe: (listener: (height: number) => void) => {
        listeners.add(listener);
        return () => listeners.delete(listener);
      },
    };
    const fake = fakeList(800);
    const hook = await renderHook(() =>
      useChatScroll({ chatId: null, messagesLength: 0, streamActive: false, windowHeight: 800, keyboardSteps }),
    );
    (hook.result.current.listRef as { current: unknown }).current = fake.list;
    for (const step of [80, 160, 240, 320]) {
      fake.state.rows = 800 + step;
      await act(async () => {
        listeners.forEach((listener) => listener(step));
        hook.result.current.listScroll.onContentSizeChange(390, 800 + step);
        hook.result.current.listScroll.onLayoutCommit();
        jest.advanceTimersByTime(100);
      });
    }
    expect(fake.scroller.scrollToEnd).not.toHaveBeenCalled();
    expect(fake.list.scrollToEnd).not.toHaveBeenCalled();
  });

  it("pins again once the first message lands", async () => {
    const fake = fakeList(600);
    const hook = await mountScroll(fake, { chatId: null, messagesLength: 0, streamActive: false });
    await act(async () => {
      hook.result.current.listScroll.onLayoutCommit();
    });
    await hook.rerender({ chatId: null, messagesLength: 2, streamActive: true });
    fake.state.rows = 1300;
    await act(async () => {
      hook.result.current.listScroll.onLayoutCommit();
    });
    expect(fake.scroller.scrollToEnd).toHaveBeenCalledWith({ animated: false });
  });
});

describe("useChatScroll pins to the bottom from layout", () => {
  const props: Props = { chatId: "chat-a", messagesLength: 4, streamActive: true };

  it("follows rows that grew, in the commit that measured them", async () => {
    const fake = fakeList(1000);
    const { result } = await mountScroll(fake, props);
    await act(async () => {
      result.current.listScroll.onLayoutCommit();
    });
    fake.scroller.scrollToEnd.mockClear();

    fake.state.rows = 1060;
    await act(async () => {
      result.current.listScroll.onLayoutCommit();
    });
    expect(fake.scroller.scrollToEnd).toHaveBeenCalledWith({ animated: false });
    // FlashList's own scrollToEnd waits a tick: the native scroller is used instead.
    expect(fake.list.scrollToEnd).not.toHaveBeenCalled();

    // A commit with nothing new does not scroll again.
    fake.scroller.scrollToEnd.mockClear();
    await act(async () => {
      result.current.listScroll.onLayoutCommit();
    });
    expect(fake.scroller.scrollToEnd).not.toHaveBeenCalled();
  });

  it("does not pull the list while the reader drags it, and follows again after", async () => {
    const fake = fakeList(1000);
    const { result } = await mountScroll(fake, props);
    await act(async () => {
      result.current.listScroll.onLayoutCommit();
    });
    fake.scroller.scrollToEnd.mockClear();

    await act(async () => {
      result.current.listScroll.onReaderScrollBegin();
    });
    fake.state.rows = 1100;
    await act(async () => {
      result.current.listScroll.onLayoutCommit();
    });
    expect(fake.scroller.scrollToEnd).not.toHaveBeenCalled();

    fake.state.offset = 500;
    await act(async () => {
      result.current.handleScrollEnd();
    });
    fake.state.rows = 1150;
    await act(async () => {
      result.current.listScroll.onLayoutCommit();
    });
    expect(fake.scroller.scrollToEnd).toHaveBeenCalledTimes(1);
  });

  // Review of 2026-12-20: a drag up of up to ~280 pt (the arrow's band) left the reader "at
  // the bottom", so the next growth of a streaming reply pulled them back down.
  it.each([100, 200, 279])("lets go after the reader drags %p pt up, and shows the arrow", async (up) => {
    const fake = fakeList(1000);
    const { result } = await mountScroll(fake, props);
    await act(async () => {
      result.current.listScroll.onLayoutCommit();
    });
    fake.scroller.scrollToEnd.mockClear();
    await act(async () => {
      result.current.handleScroll(scrollEvent(400, 1000)); // at the end
      result.current.listScroll.onReaderDragBegin();
    });
    fake.state.offset = 400 - up;
    await act(async () => {
      result.current.listScroll.onReaderScrollEndDrag(scrollEvent(400 - up, 1000));
    });
    fake.state.rows = 1100;
    await act(async () => {
      result.current.listScroll.onLayoutCommit();
    });
    expect(fake.scroller.scrollToEnd).not.toHaveBeenCalled();
    expect(result.current.showScrollToBottom).toBe(true);
  });

  // Review of #3153: growth under a finger that barely moved read as the reader scrolling up.
  it("keeps following when the reply grew under a finger that barely moved", async () => {
    const fake = fakeList(1000);
    const { result } = await mountScroll(fake, props);
    await act(async () => {
      result.current.listScroll.onLayoutCommit();
      result.current.handleScroll(scrollEvent(400, 1000));
      result.current.listScroll.onReaderDragBegin();
    });
    fake.state.rows = 1100; // 100 pt streamed in while the finger held the list
    fake.state.offset = 380;
    await act(async () => {
      result.current.listScroll.onLayoutCommit();
      result.current.listScroll.onReaderScrollEndDrag(scrollEvent(380, 1100));
    });
    fake.scroller.scrollToEnd.mockClear();
    fake.state.rows = 1150;
    await act(async () => {
      result.current.listScroll.onLayoutCommit();
    });
    expect(fake.scroller.scrollToEnd).toHaveBeenCalledTimes(1);
    expect(result.current.showScrollToBottom).toBe(false);
  });

  it("lets go after a flick up, once its momentum stops", async () => {
    const fake = fakeList(1000);
    const { result } = await mountScroll(fake, props);
    await act(async () => {
      result.current.listScroll.onLayoutCommit();
      result.current.handleScroll(scrollEvent(400, 1000));
      result.current.listScroll.onReaderDragBegin();
      result.current.listScroll.onReaderScrollEndDrag(scrollEvent(350, 1000, 600, 2));
      result.current.listScroll.onReaderScrollBegin(); // the flick's momentum
    });
    fake.state.offset = 200;
    await act(async () => {
      result.current.handleScrollEnd();
    });
    fake.scroller.scrollToEnd.mockClear();
    fake.state.rows = 1100;
    await act(async () => {
      result.current.listScroll.onLayoutCommit();
    });
    expect(fake.scroller.scrollToEnd).not.toHaveBeenCalled();
    expect(result.current.showScrollToBottom).toBe(true);
  });

  it("follows again when the arrow is tapped mid-flick", async () => {
    const fake = fakeList(1000);
    const { result } = await mountScroll(fake, props);
    await act(async () => {
      result.current.listScroll.onLayoutCommit();
      result.current.handleScroll(scrollEvent(400, 1000));
      result.current.listScroll.onReaderDragBegin();
      result.current.listScroll.onReaderScrollEndDrag(scrollEvent(300, 1000, 600, 2));
      result.current.listScroll.onReaderScrollBegin();
      result.current.scrollToLatest();
    });
    fake.state.offset = 250; // the arrow's scroll ended short: the reply grew meanwhile
    await act(async () => {
      result.current.handleScrollEnd();
    });
    fake.scroller.scrollToEnd.mockClear();
    fake.state.rows = 1100;
    await act(async () => {
      result.current.listScroll.onLayoutCommit();
    });
    expect(fake.scroller.scrollToEnd).toHaveBeenCalledTimes(1);
  });

  // Review of #3153: asked with no event, FlashList gives its rows only, short of the header,
  // padding and footer (the keyboard's lift). A reader 150 pt up measured as at the end.
  it("measures a stop with no event against the whole content, not the rows", async () => {
    const fake = fakeList(1000); // rows; the content adds 200 pt of header, padding and footer
    const { result } = await mountScroll(fake, props);
    await act(async () => {
      result.current.listScroll.onContentSizeChange(390, 1200);
      result.current.listScroll.onLayoutCommit();
      result.current.handleScroll(scrollEvent(600, 1200)); // at the end
      result.current.listScroll.onReaderDragBegin();
      result.current.listScroll.onReaderScrollEndDrag(scrollEvent(500, 1200, 600, 2)); // a flick up
    });
    fake.state.offset = 450;
    await act(async () => {
      jest.runOnlyPendingTimers(); // no momentum end came: the stop is measured without an event
    });
    expect(result.current.showScrollToBottom).toBe(true);
    fake.scroller.scrollToEnd.mockClear();
    await act(async () => {
      result.current.listScroll.onContentSizeChange(390, 1300);
    });
    expect(fake.scroller.scrollToEnd).not.toHaveBeenCalled();
  });

  it("pulls a short thread that grew under a still finger back to its end", async () => {
    const fake = fakeList(500);
    const { result } = await mountScroll(fake, props);
    await act(async () => {
      result.current.listScroll.onContentSizeChange(390, 500);
      result.current.listScroll.onLayoutCommit();
      result.current.handleScroll(scrollEvent(0, 500));
      result.current.listScroll.onReaderDragBegin();
    });
    fake.state.rows = 1100; // the reply grew 600 pt under the finger
    fake.scroller.scrollToEnd.mockClear();
    await act(async () => {
      result.current.listScroll.onContentSizeChange(390, 1100);
      result.current.listScroll.onReaderScrollEndDrag(scrollEvent(0, 1100));
    });
    expect(fake.scroller.scrollToEnd).toHaveBeenCalled();
    expect(result.current.showScrollToBottom).toBe(false);
  });

  // Review of #3153: a grab mid-flick up keeps the flick's start, so the slow release that
  // follows counts the whole way up, not just the last few points from the grab.
  it("lets go after a flick up that a finger caught and then let go slowly", async () => {
    const fake = fakeList(1000);
    const { result } = await mountScroll(fake, props);
    await act(async () => {
      result.current.listScroll.onLayoutCommit();
      result.current.handleScroll(scrollEvent(400, 1000)); // at the end
      result.current.listScroll.onReaderDragBegin();
      result.current.listScroll.onReaderScrollEndDrag(scrollEvent(380, 1000, 600, 2)); // flick up
      result.current.listScroll.onReaderScrollBegin();
      result.current.handleScroll(scrollEvent(350, 1000));
      result.current.listScroll.onReaderDragBegin(); // caught at 350
    });
    fake.state.offset = 300;
    fake.scroller.scrollToEnd.mockClear();
    await act(async () => {
      result.current.listScroll.onReaderScrollEndDrag(scrollEvent(300, 1000)); // slow, 50 pt more
    });
    expect(fake.scroller.scrollToEnd).not.toHaveBeenCalled();
    expect(result.current.showScrollToBottom).toBe(true);
  });

  // Review of #3153: a momentum's end settles with its own event, which holds the content the
  // reply grew to before the list reported it.
  it("settles a momentum's end by its own event, not the last reported content", async () => {
    const fake = fakeList(1000);
    const { result } = await mountScroll(fake, props);
    await act(async () => {
      result.current.listScroll.onContentSizeChange(390, 1000);
      result.current.listScroll.onLayoutCommit();
      result.current.handleScroll(scrollEvent(400, 1000));
      result.current.listScroll.onReaderDragBegin();
      result.current.listScroll.onReaderScrollEndDrag(scrollEvent(390, 1000, 600, 2));
      result.current.listScroll.onReaderScrollBegin();
    });
    fake.state.offset = 380; // the flick moved 20 pt; the reply grew 300 pt under it
    fake.scroller.scrollToEnd.mockClear();
    await act(async () => {
      result.current.handleScrollEnd(scrollEvent(380, 1300));
    });
    expect(fake.scroller.scrollToEnd).toHaveBeenCalled(); // the pin held: back to the end
    expect(result.current.showScrollToBottom).toBe(false);
  });

  it("counts an upward drag after a flick down was caught near the end", async () => {
    const fake = fakeList(1000);
    const { result } = await mountScroll(fake, props);
    await act(async () => {
      result.current.listScroll.onLayoutCommit();
      result.current.handleScroll(scrollEvent(100, 1000)); // far up
      result.current.listScroll.onReaderDragBegin();
      result.current.listScroll.onReaderScrollEndDrag(scrollEvent(150, 1000, 600, -2)); // flick down
      result.current.listScroll.onReaderScrollBegin();
      result.current.handleScroll(scrollEvent(400, 1000)); // reached the end; caught there
      result.current.listScroll.onReaderDragBegin();
    });
    fake.state.offset = 250;
    await act(async () => {
      result.current.listScroll.onReaderScrollEndDrag(scrollEvent(250, 1000)); // 150 pt up, slow
    });
    expect(result.current.showScrollToBottom).toBe(true);
  });

  it("keeps following after a drag the reader ends within reach of the bottom", async () => {
    const fake = fakeList(1000);
    const { result } = await mountScroll(fake, props);
    await act(async () => {
      result.current.listScroll.onLayoutCommit();
    });
    fake.scroller.scrollToEnd.mockClear();
    fake.state.offset = 360;
    await act(async () => {
      result.current.listScroll.onReaderDragBegin();
      result.current.listScroll.onReaderScrollEndDrag(scrollEvent(360, 1000));
    });
    fake.state.rows = 1100;
    await act(async () => {
      result.current.listScroll.onLayoutCommit();
    });
    expect(fake.scroller.scrollToEnd).toHaveBeenCalledTimes(1);
  });

  // Review of 2026-12-20: on Android the app's own animated scroll (the arrow, a send, the
  // keyboard) sends a momentum's begin and end too; that end is not where the reader stopped.
  it("is not let go by an animated scroll's momentum (Android)", async () => {
    const fake = fakeList(1000);
    const { result } = await mountScroll(fake, props);
    await act(async () => {
      result.current.listScroll.onLayoutCommit();
    });
    fake.scroller.scrollToEnd.mockClear();
    await act(async () => {
      result.current.listScroll.onReaderScrollBegin();
    });
    fake.state.offset = 250;
    await act(async () => {
      result.current.handleScrollEnd();
    });
    fake.state.rows = 1100;
    await act(async () => {
      result.current.listScroll.onLayoutCommit();
    });
    expect(fake.scroller.scrollToEnd).toHaveBeenCalledTimes(1);
    expect(result.current.showScrollToBottom).toBe(false);
  });

  it("is not let go by a programmatic scroll's end in the band (the arrow, the pin)", async () => {
    const fake = fakeList(1000);
    const { result } = await mountScroll(fake, props);
    await act(async () => {
      result.current.listScroll.onLayoutCommit();
    });
    fake.scroller.scrollToEnd.mockClear();
    fake.state.offset = 250;
    await act(async () => {
      result.current.handleScrollEnd();
    });
    fake.state.rows = 1100;
    await act(async () => {
      result.current.listScroll.onLayoutCommit();
    });
    expect(fake.scroller.scrollToEnd).toHaveBeenCalledTimes(1);
  });

  // Review of 2026-12-20: a short thread that grew past the screen under the reader's finger
  // was scrolled to its end mid-drag (the overflow pin skipped the drag guard).
  it("does not pin a thread that outgrew the screen while the reader drags it", async () => {
    const fake = fakeList(590);
    const { result } = await mountScroll(fake, props);
    await act(async () => {
      result.current.listScroll.onLayoutCommit();
      result.current.listScroll.onContentSizeChange(390, 590);
    });
    fake.scroller.scrollToEnd.mockClear();
    await act(async () => {
      result.current.listScroll.onReaderScrollBegin();
    });
    fake.state.rows = 615;
    await act(async () => {
      result.current.listScroll.onContentSizeChange(390, 615);
    });
    expect(fake.scroller.scrollToEnd).not.toHaveBeenCalled();

    fake.state.offset = 15;
    await act(async () => {
      result.current.handleScrollEnd();
    });
    fake.state.rows = 640;
    await act(async () => {
      result.current.listScroll.onContentSizeChange(390, 640);
    });
    expect(fake.scroller.scrollToEnd).toHaveBeenCalled();
  });

  it("stays put once the reader scrolled away from the bottom", async () => {
    const fake = fakeList(3000);
    const { result } = await mountScroll(fake, props);
    await act(async () => {
      result.current.handleScroll(scrollEvent(200, 3000));
    });
    fake.state.rows = 3200;
    await act(async () => {
      result.current.listScroll.onLayoutCommit();
    });
    expect(fake.scroller.scrollToEnd).not.toHaveBeenCalled();
  });

  it("follows the scroll content too (a settling reply's padding and chrome)", async () => {
    const fake = fakeList(1000);
    const { result } = await mountScroll(fake, props);
    await act(async () => {
      result.current.listScroll.onContentSizeChange(390, 1300);
    });
    fake.scroller.scrollToEnd.mockClear();
    await act(async () => {
      result.current.listScroll.onContentSizeChange(390, 1340);
    });
    expect(fake.scroller.scrollToEnd).toHaveBeenCalledWith({ animated: false });
  });

  it("leaves a thread that fits the screen alone", async () => {
    const fake = fakeList(300);
    const { result } = await mountScroll(fake, props);
    fake.state.rows = 360;
    await act(async () => {
      result.current.listScroll.onLayoutCommit();
    });
    expect(fake.scroller.scrollToEnd).not.toHaveBeenCalled();
  });
});

type TouchScroll = {
  onReaderTouchStart: (e: GestureResponderEvent) => void;
  onReaderTouchEnd: (e: GestureResponderEvent) => void;
};

/** A finger landing at `from` and lifting at `to` (and `toX` across) in the thread. */
async function touch(scroll: TouchScroll, from: number, to = from, toX = 200) {
  await act(async () => {
    scroll.onReaderTouchStart({ nativeEvent: { pageX: 200, pageY: from } } as GestureResponderEvent);
    scroll.onReaderTouchEnd({ nativeEvent: { pageX: toX, pageY: to } } as GestureResponderEvent);
  });
}

describe("useChatScroll leaves what the reader tapped in place", () => {
  const idle: Props = { chatId: "chat-a", messagesLength: 4, streamActive: false };

  async function atEnd(props: Props) {
    const fake = fakeList(1000);
    fake.state.offset = 400;
    const hook = await mountScroll(fake, props);
    await act(async () => {
      hook.result.current.listScroll.onLayoutCommit();
    });
    fake.scroller.scrollToEnd.mockClear();
    return { fake, hook };
  }

  it("lets a quiz's result grow below its options, and leaves the end", async () => {
    // Followed to the end, Check pushed the options up about 175 pt (QA walk, 2026-12-02).
    const { fake, hook } = await atEnd(idle);
    await touch(hook.result.current.listScroll, 520);
    fake.state.rows = 1175;
    await act(async () => {
      hook.result.current.listScroll.onLayoutCommit();
    });
    expect(fake.scroller.scrollToEnd).not.toHaveBeenCalled();
    expect(hook.result.current.showScrollToBottom).toBe(true);
    // Nor is later growth followed: the reader is no longer at the end.
    fake.state.rows = 1260;
    await act(async () => {
      jest.advanceTimersByTime(3000);
      hook.result.current.listScroll.onLayoutCommit();
    });
    expect(fake.scroller.scrollToEnd).not.toHaveBeenCalled();
  });

  it("follows growth long after a tap, after a drag, and while a reply streams", async () => {
    const late = await atEnd(idle);
    await touch(late.hook.result.current.listScroll, 520);
    await act(async () => {
      jest.advanceTimersByTime(2000);
    });
    late.fake.state.rows = 1060;
    await act(async () => {
      late.hook.result.current.listScroll.onLayoutCommit();
    });
    expect(late.fake.scroller.scrollToEnd).toHaveBeenCalledWith({ animated: false });

    const dragged = await atEnd(idle);
    await touch(dragged.hook.result.current.listScroll, 520, 380);
    dragged.fake.state.rows = 1060;
    await act(async () => {
      dragged.hook.result.current.listScroll.onLayoutCommit();
    });
    expect(dragged.fake.scroller.scrollToEnd).toHaveBeenCalledWith({ animated: false });

    // A sideways swipe (a wide table, a diagram) is no tap.
    const swiped = await atEnd(idle);
    await touch(swiped.hook.result.current.listScroll, 520, 520, 40);
    swiped.fake.state.rows = 1060;
    await act(async () => {
      swiped.hook.result.current.listScroll.onLayoutCommit();
    });
    expect(swiped.fake.scroller.scrollToEnd).toHaveBeenCalledWith({ animated: false });

    const streaming = await atEnd({ ...idle, streamActive: true });
    await touch(streaming.hook.result.current.listScroll, 520);
    streaming.fake.state.rows = 1060;
    await act(async () => {
      streaming.hook.result.current.listScroll.onLayoutCommit();
    });
    expect(streaming.fake.scroller.scrollToEnd).toHaveBeenCalledWith({ animated: false });
  });

  it("follows a reply's settling growth after a tap made while it streamed", async () => {
    // Follow-up questions, sources and a picture land just after the stream ends.
    const { fake, hook } = await atEnd({ ...idle, streamActive: true });
    await touch(hook.result.current.listScroll, 520);
    await hook.rerender(idle);
    fake.state.rows = 1180;
    await act(async () => {
      hook.result.current.listScroll.onLayoutCommit();
    });
    expect(fake.scroller.scrollToEnd).toHaveBeenCalledWith({ animated: false });
  });

  const reply = (fields: Partial<Message> = {}): Message =>
    ({ id: "m-4", role: "assistant", content: "Answer", model: null, created_at: "t", ...fields }) as Message;

  /** A reply ends, `seconds` pass with `lastMessage` as the thread's newest, the reader taps, rows grow. */
  async function tapAfterReply(lastMessage: Message, seconds: number) {
    const { fake, hook } = await atEnd({ ...idle, streamActive: true, lastMessage: reply() });
    await hook.rerender({ ...idle, lastMessage });
    await act(async () => {
      jest.advanceTimersByTime(seconds * 1000);
    });
    await touch(hook.result.current.listScroll, 520);
    fake.state.rows = 1180;
    await act(async () => {
      hook.result.current.listScroll.onLayoutCommit();
    });
    return fake.scroller.scrollToEnd;
  }

  it("follows follow-up questions that land after a tap just after the reply ended", async () => {
    // Copy or Listen tapped as the reply finished; its follow-up questions land after done.
    expect(await tapAfterReply(reply(), 2)).toHaveBeenCalledWith({ animated: false });
  });

  it("follows a photo still on its way after a tap", async () => {
    const pending = reply({ related_prompts: [], photo_pending_until: Date.now() + 20_000 });
    expect(await tapAfterReply(pending, 2)).toHaveBeenCalledWith({ animated: false });
  });

  // Audit 1.5 (2026-12-20): a quiz's Check within 12 s of its reply jumped the list to the end,
  // though nothing of the reply was left to land.
  it.each([
    ["its follow-up questions came", reply({ related_prompts: ["Why?"] })],
    ["it has none (the server said so)", reply({ related_prompts: [] })],
  ])("leaves a quiz's result in place 3 s after a reply once %s", async (_case, settled) => {
    expect(await tapAfterReply(settled, 3)).not.toHaveBeenCalled();
  });

  it("gives up waiting for follow-ups that never came (a dropped connection)", async () => {
    expect(await tapAfterReply(reply(), 13)).not.toHaveBeenCalled();
  });

  it("follows the keyboard's spacer after a tap (content, not rows)", async () => {
    const { fake, hook } = await atEnd(idle);
    await touch(hook.result.current.listScroll, 520);
    await act(async () => {
      hook.result.current.listScroll.onContentSizeChange(390, 1000);
    });
    fake.scroller.scrollToEnd.mockClear();
    await act(async () => {
      hook.result.current.listScroll.onContentSizeChange(390, 1300);
    });
    expect(fake.scroller.scrollToEnd).toHaveBeenCalledWith({ animated: false });
  });

  it("leaves a small result in place, its content change too", async () => {
    const { fake, hook } = await atEnd(idle);
    await act(async () => {
      hook.result.current.listScroll.onContentSizeChange(390, 1100);
    });
    fake.scroller.scrollToEnd.mockClear();
    await touch(hook.result.current.listScroll, 520);
    fake.state.rows = 1040;
    await act(async () => {
      hook.result.current.listScroll.onLayoutCommit();
      hook.result.current.listScroll.onContentSizeChange(390, 1140);
    });
    expect(fake.scroller.scrollToEnd).not.toHaveBeenCalled();
  });

  it("keeps its list handlers across renders", async () => {
    const { hook } = await atEnd(idle);
    const before = hook.result.current.listScroll;
    await hook.rerender(idle);
    expect(hook.result.current.listScroll.onContentSizeChange).toBe(before.onContentSizeChange);
    expect(hook.result.current.listScroll.onLayoutCommit).toBe(before.onLayoutCommit);
    expect(hook.result.current.listScroll.onReaderTouchEnd).toBe(before.onReaderTouchEnd);
  });

  it("follows a tap that sent a message (a follow-up question)", async () => {
    const { fake, hook } = await atEnd(idle);
    await touch(hook.result.current.listScroll, 700);
    await hook.rerender({ ...idle, messagesLength: 5 });
    fake.state.rows = 1120;
    await act(async () => {
      hook.result.current.listScroll.onLayoutCommit();
    });
    expect(fake.scroller.scrollToEnd).toHaveBeenCalledWith({ animated: false });
  });
});

describe("useChatScroll waits out a flick", () => {
  const props: Props = { chatId: "chat-a", messagesLength: 4, streamActive: true };

  /** A thread at its bottom, its rows measured once. */
  async function atBottom() {
    const fake = fakeList(1000);
    fake.state.offset = 400;
    const hook = await mountScroll(fake, props);
    await act(async () => {
      hook.result.current.listScroll.onLayoutCommit();
    });
    fake.scroller.scrollToEnd.mockClear();
    return { fake, ...hook };
  }

  async function grow(fake: ReturnType<typeof fakeList>, result: { current: ReturnType<typeof useChatScroll> }) {
    fake.state.rows += 50;
    await act(async () => {
      result.current.listScroll.onLayoutCommit();
    });
  }

  it("does not pull the list from the drag's release until its momentum ends", async () => {
    const { fake, result } = await atBottom();
    await act(async () => {
      result.current.listScroll.onReaderScrollBegin();
      result.current.listScroll.onReaderScrollEndDrag(scrollEvent(400, 1000, 600, 1.5));
    });
    // Between the release and the momentum's start the reader still moves the list.
    await grow(fake, result);
    await act(async () => {
      result.current.listScroll.onReaderScrollBegin();
    });
    await grow(fake, result);
    expect(fake.scroller.scrollToEnd).not.toHaveBeenCalled();

    fake.state.offset = fake.state.rows - 600;
    await act(async () => {
      result.current.handleScrollEnd();
    });
    await grow(fake, result);
    expect(fake.scroller.scrollToEnd).toHaveBeenCalledTimes(1);
  });

  it("follows again when no momentum comes after a flick", async () => {
    const { fake, result } = await atBottom();
    await act(async () => {
      result.current.listScroll.onReaderScrollBegin();
      result.current.listScroll.onReaderScrollEndDrag(scrollEvent(400, 1000, 600, 1.5));
    });
    await act(async () => {
      jest.advanceTimersByTime(MOMENTUM_WAIT_MS);
    });
    await grow(fake, result);
    expect(fake.scroller.scrollToEnd).toHaveBeenCalledTimes(1);
  });

  it("ends a drag let go without speed at once", async () => {
    const { fake, result } = await atBottom();
    await act(async () => {
      result.current.listScroll.onReaderScrollBegin();
      result.current.listScroll.onReaderScrollEndDrag(scrollEvent(400, 1000));
    });
    await grow(fake, result);
    expect(fake.scroller.scrollToEnd).toHaveBeenCalledTimes(1);
  });
});

describe("useChatScroll opens a chat at its end", () => {
  const closed: Props = { chatId: null, messagesLength: 0, streamActive: false };

  it("draws an opened chat once a commit finds it at its end", async () => {
    const fake = fakeList(2000);
    const { result, rerender } = await mountScroll(fake, closed);
    await rerender({ chatId: "chat-b", messagesLength: 12, streamActive: false });
    expect(result.current.listScroll.hidden).toBe(true);

    await act(async () => {
      result.current.listScroll.onLayoutCommit();
    });
    expect(fake.scroller.scrollToEnd).toHaveBeenCalledWith({ animated: false });
    expect(result.current.listScroll.hidden).toBe(true);

    fake.state.offset = 1400;
    await act(async () => {
      result.current.listScroll.onLayoutCommit();
    });
    expect(result.current.listScroll.hidden).toBe(false);
  });

  it("draws an opened chat that fits the screen at once", async () => {
    const fake = fakeList(400);
    const { result, rerender } = await mountScroll(fake, closed);
    await rerender({ chatId: "chat-b", messagesLength: 2, streamActive: false });
    expect(result.current.listScroll.hidden).toBe(true);
    await act(async () => {
      result.current.listScroll.onLayoutCommit();
    });
    expect(result.current.listScroll.hidden).toBe(false);
    expect(fake.scroller.scrollToEnd).not.toHaveBeenCalled();
  });

  it("draws it after a short wait if the list never reports its end", async () => {
    const fake = fakeList(2000);
    const { result, rerender } = await mountScroll(fake, closed);
    await rerender({ chatId: "chat-b", messagesLength: 12, streamActive: false });
    expect(result.current.listScroll.hidden).toBe(true);
    await act(async () => {
      jest.advanceTimersByTime(300);
    });
    expect(result.current.listScroll.hidden).toBe(false);
  });

  it("never hides a new chat taking its id under its first message", async () => {
    const fake = fakeList(200);
    const { result, rerender } = await mountScroll(fake, { chatId: null, messagesLength: 1, streamActive: false });
    await rerender({ chatId: "chat-c", messagesLength: 1, streamActive: false });
    expect(result.current.listScroll.hidden).toBe(false);
  });
});

describe("useChatScroll leaves a highlighted search hit to its own scroll", () => {
  it("does not put a chat opened for a hit at its end, nor pull it there as rows grow", async () => {
    const fake = fakeList(2000);
    const { result, rerender } = await mountScroll(fake, { chatId: null, messagesLength: 0, streamActive: false });
    await act(async () => {
      result.current.holdForHighlight(true);
    });
    await rerender({ chatId: "chat-b", messagesLength: 12, streamActive: false });
    expect(result.current.listScroll.hidden).toBe(false);

    await act(async () => {
      result.current.listScroll.onLayoutCommit();
      result.current.listScroll.onListLayout(600);
      result.current.listScroll.onContentSizeChange(390, 2000);
    });
    // The highlight scrolls the list to the hit, well above the end.
    fake.state.offset = 700;
    await act(async () => {
      result.current.handleScroll(scrollEvent(700, 2000));
    });
    fake.state.rows = 2100;
    await act(async () => {
      result.current.listScroll.onLayoutCommit();
      result.current.listScroll.onContentSizeChange(390, 2100);
    });
    expect(fake.scroller.scrollToEnd).not.toHaveBeenCalled();

    // The highlight over, the reader is still at the hit: growth is not followed.
    await act(async () => {
      result.current.holdForHighlight(false);
    });
    fake.state.rows = 2200;
    await act(async () => {
      result.current.listScroll.onLayoutCommit();
      result.current.listScroll.onContentSizeChange(390, 2200);
    });
    expect(fake.scroller.scrollToEnd).not.toHaveBeenCalled();

    // Once the reader is back at the bottom, growth is followed again.
    fake.state.offset = 1600;
    await act(async () => {
      result.current.handleScroll(scrollEvent(1600, 2200));
    });
    fake.state.rows = 2300;
    await act(async () => {
      result.current.listScroll.onLayoutCommit();
    });
    expect(fake.scroller.scrollToEnd).toHaveBeenCalledWith({ animated: false });
  });

  it("draws a chat already opening where it is once its hit is known", async () => {
    const fake = fakeList(2000);
    const { result, rerender } = await mountScroll(fake, { chatId: null, messagesLength: 0, streamActive: false });
    await rerender({ chatId: "chat-b", messagesLength: 12, streamActive: false });
    expect(result.current.listScroll.hidden).toBe(true);

    await act(async () => {
      result.current.holdForHighlight(true);
    });
    expect(result.current.listScroll.hidden).toBe(false);
    await act(async () => {
      result.current.listScroll.onLayoutCommit();
    });
    expect(fake.scroller.scrollToEnd).not.toHaveBeenCalled();
  });
});

describe("useChatScroll keyboard steps", () => {
  it("do not pull the list while the reader drags it (an interactive keyboard dismiss)", async () => {
    const listeners = new Set<(height: number) => void>();
    const keyboardSteps = {
      subscribe: (listener: (height: number) => void) => {
        listeners.add(listener);
        return () => { listeners.delete(listener); };
      },
    };
    const fake = fakeList(1600);
    fake.state.offset = 1000;
    const hook = await renderHook(() => useChatScroll({
      chatId: "chat-a", messagesLength: 8, streamActive: false, windowHeight: 800, keyboardSteps,
    }));
    (hook.result.current.listRef as { current: unknown }).current = fake.list;
    await act(async () => { jest.advanceTimersByTime(400); });
    fake.list.scrollToEnd.mockClear();
    fake.scroller.scrollToEnd.mockClear();

    await act(async () => { hook.result.current.listScroll.onReaderScrollBegin(); });
    await act(async () => {
      for (const height of [300, 250, 200]) {
        listeners.forEach((listener) => listener(height));
        jest.advanceTimersByTime(60);
      }
    });
    expect(fake.list.scrollToEnd).not.toHaveBeenCalled();
    expect(fake.scroller.scrollToEnd).not.toHaveBeenCalled();
  });
});

// Image generation and live talk call it after every picture and voice turn: no haptic
// there. The scroll button's press plays its own (ChatScrollFab).
it("scrolls to the latest message without a haptic of its own", async () => {
  jest.mocked(tap).mockClear();
  const fake = fakeList(2000);
  const { result } = await mountScroll(fake, { chatId: "chat-a", messagesLength: 4, streamActive: false });
  await act(async () => { result.current.scrollToLatest(); });
  expect(fake.list.scrollToEnd).toHaveBeenCalled();
  expect(tap).not.toHaveBeenCalled();
});
