import React from "react";
import * as Clipboard from "expo-clipboard";
import { StyleSheet } from "react-native";
import { act, fireEvent, render } from "@testing-library/react-native";

import { ClarifyActionsProvider } from "@/components/rich/clarifyContext";
import { MessageBubble } from "@/features/chat/components/MessageBubble";
import { PLANS_PROFILE_STALE_MS, ProfileRereadContext } from "@/contexts/profileReread";
import { readReplyAloud, stopReadingAloud } from "@/features/speech/model/pronunciation";
import { endReadAloud } from "@/features/speech/model/readAloudSession";
import type { Message } from "@/lib/api";
import { selection, tap } from "@/lib/haptics";
import { withAlpha } from "@/lib/theme/colors";

let mockShowLiveClock = false;
let mockMarkdownPresented = false;
let mockHasContent = true;

jest.mock("@/ui/icons/Icon", () => {
  const { Text: MockText } =
    jest.requireActual("react-native") as typeof import("react-native");
  return {
    Icon: ({ name, color }: { name: string; color?: string }) => (
      <MockText testID={`icon-${name}`} accessibilityHint={color}>{name}</MockText>
    ),
  };
});
jest.mock("@/features/chat/components/UserMessageContent", () => {
  const { Text: MockText } =
    jest.requireActual("react-native") as typeof import("react-native");
  return {
    UserMessageContent: ({ message, actionsHint }: { message: Message; actionsHint?: string }) => (
      <MockText accessibilityHint={actionsHint}>{message.content}</MockText>
    ),
  };
});
jest.mock("@/components/markdown/MarkdownContent", () => {
  const { Text: MockText } =
    jest.requireActual("react-native") as typeof import("react-native");
  return {
    MarkdownContent: ({ content, presented }: { content: string; presented?: boolean }) => (
      <MockText testID={presented ? "markdown-presented" : "markdown"}>{content}</MockText>
    ),
  };
});
jest.mock("@/features/attachments/components/ChatMessageImageStrip", () => ({
  ChatMessageImageStrip: () => null,
}));
let mockRetry: (() => void) | undefined;
jest.mock("@/features/images/components/ImageGenPlaceholder", () => {
  const { View: MockView } = jest.requireActual("react-native") as typeof import("react-native");
  return { ImageGenPlaceholder: ({ startedAt, onRetry }: { startedAt?: number; onRetry?: () => void }) => ((mockRetry = onRetry), (
    <MockView testID="image-gen-placeholder" accessibilityLabel={String(startedAt)} />
  )) };
});
jest.mock("@/ui/feedback/ActionShimmer", () => ({
  ActionShimmer: () => null,
}));
jest.mock("@/features/chat/components/SearchSourcesStack", () => ({
  SearchSourcesStack: () => null,
}));
jest.mock("@/components/rich/LazyHeavyRich", () => ({
  LazyCircularClockBlock: ({ content }: { content: string }) => {
    const { Text: MockText } =
      jest.requireActual("react-native") as typeof import("react-native");
    return <MockText testID="lazy-message-clock">{content}</MockText>;
  },
}));
jest.mock("@/components/markdown/MarkdownErrorBoundary", () => ({
  MarkdownErrorBoundary: ({ children }: { children: React.ReactNode }) =>
    children,
}));
jest.mock("@/features/chat/components/RecallTypingIndicator", () => {
  const { View: MockView } = jest.requireActual("react-native") as typeof import("react-native");
  return {
    RecallTypingIndicator: ({ phase }: { phase?: string }) => (
      <MockView testID={`typing-indicator-${phase ?? "none"}`} />
    ),
  };
});
jest.mock("@/features/chat/components/StreamProgressLabel", () => {
  const { Text: MockText } = jest.requireActual("react-native") as typeof import("react-native");
  return {
    StreamProgressLabel: ({ phase, startedAt }: { phase: string; startedAt?: number }) => (
      <MockText testID={`progress-${phase}`}>{String(startedAt)}</MockText>
    ),
  };
});
jest.mock("@/components/rich/messageScope", () => ({
  AssistantMessageScope: ({ children }: { children: React.ReactNode }) => children,
}));
let mockAuthUser: {
  plan: string;
  features: string[];
  locale: string;
  reply_voice?: string | null;
} | null = null;
jest.mock("@/contexts/AuthContext", () => ({
  useAuth: () => ({ user: mockAuthUser }),
  useAuthUserReader: () => () => mockAuthUser,
  useAuthToken: () => "token",
}));
let mockFeedback: { error: jest.Mock; info: jest.Mock } | null = null;
jest.mock("@/contexts/actionFeedbackCore", () => ({
  useActionFeedbackOptional: () => mockFeedback,
}));
jest.mock("@/features/chat/hooks/useAssistantMessageContent", () => ({
  useAssistantMessageContent: ({ isUser }: { isUser: boolean }) => ({
    hasContent: mockHasContent,
    showActionSlot: !isUser,
    actionsReady: !isUser,
    showLiveClock: mockShowLiveClock,
    clockTimezone: "America/New_York",
    images: [],
    showImages: false,
    markdownContent: isUser ? "" : "Assistant reply",
    hasMarkdown: !isUser,
    showSearchSources: false,
    searchSources: [],
    markdownStreamMode: false,
    markdownResetKey: "test",
    markdownPresented: mockMarkdownPresented,
  }),
}));
jest.mock("@/lib/haptics", () => ({
  notifySuccess: jest.fn(),
  notifyWarning: jest.fn(),
  selection: jest.fn(),
  tap: jest.fn(),
}));
// As the real one does, a reading holds the read-aloud session (the row's icon reads it).
let mockReading: Promise<unknown> = Promise.resolve({ ok: true });
jest.mock("@/features/speech/model/pronunciation", () => {
  const session = jest.requireActual("@/features/speech/model/readAloudSession");
  return {
    readAloudIsCut: jest.fn(() => false),
    readReplyAloud: jest.fn(async (messageId: string) => {
      const id = session.startReadAloud(messageId);
      const result = await mockReading;
      session.endReadAloud(id);
      return result;
    }),
    stopReadingAloud: jest.fn(() => session.endReadAloud()),
  };
});
// A test that leaves a reading going would show the next test's row as reading.
afterEach(async () => {
  mockReading = Promise.resolve({ ok: true });
  await act(async () => endReadAloud());
});
jest.mock("@/lib/theme/colors", () => ({
  withAlpha: jest.requireActual("@/lib/theme/colors").withAlpha,
  useTheme: () => ({
    primary: "#36f",
    textSecondary: "#666",
    danger: "#f00",
    success: "#0a0",
    textTertiary: "#777",
    primaryLight: "#eef",
  }),
}));

const userMessage = {
  id: "user-1",
  role: "user",
  content: "User message",
  model: null,
  created_at: "2026-01-01T00:00:00Z",
} as Message;

const assistantMessage = {
  id: "assistant-1",
  role: "assistant",
  content: "Assistant reply",
  model: "free-chat",
  created_at: "2026-01-01T00:00:00Z",
} as Message;

describe("MessageBubble tool status (S7.9)", () => {
  afterEach(() => {
    mockHasContent = true;
  });

  it("draws the image-generation card only for image generation, not a photo lookup", async () => {
    mockHasContent = false;
    const waiting = { ...assistantMessage, id: "streaming", content: "" } as Message;
    const photo = await render(
      <MessageBubble message={waiting} isGenerating streamStatus="finding_photo" />,
    );
    expect(photo.queryByTestId("image-gen-placeholder")).toBeNull();
    expect(photo.getByTestId("typing-indicator-finding_photo")).toBeTruthy();
    await photo.unmount();

    const generating = await render(
      <MessageBubble message={waiting} isGenerating streamStatus="image_gen" streamStatusStartedAt={30_000} />,
    );
    expect(generating.getByTestId("image-gen-placeholder").props.accessibilityLabel).toBe("30000");
    const picture = { ...waiting, id: "image-gen-pending", created_at: "2026-01-01T00:05:00Z" };
    await generating.rerender(<MessageBubble message={picture} isGenerating streamStatus="image_gen" />);
    expect(generating.getByTestId("image-gen-placeholder").props.accessibilityLabel).toBe(String(Date.parse(picture.created_at)));
  });

  // A picture started during a call could not be stopped: the call hides the composer's Stop.
  it("offers no Retry on a failed picture during a live talk call", async () => {
    const failed = { ...assistantMessage, content: "", image_gen_failure: "failed" as const };
    const view = await render(<MessageBubble message={failed} onRetryImageGen={jest.fn()} actionsHidden />);
    expect(mockRetry).toBeUndefined();
    await view.rerender(<MessageBubble message={failed} onRetryImageGen={jest.fn()} />);
    expect(mockRetry).toBeDefined();
  });

  it("counts thinking from its start under the typing indicator", async () => {
    mockHasContent = false;
    const waiting = { ...assistantMessage, id: "streaming", content: "" } as Message;
    const view = await render(
      <MessageBubble
        message={waiting}
        isGenerating
        streamStatus="thinking"
        streamStatusStartedAt={1234}
      />,
    );
    expect(view.getByTestId("typing-indicator-thinking")).toBeTruthy();
    expect(view.getByTestId("progress-thinking").props.children).toBe("1234");
    // Not the old rotating label: thinking has its own timed one.
    expect(view.queryByText("chat.status.thinking")).toBeNull();
  });

  it("says the answer is being checked under a reply that has streamed", async () => {
    mockHasContent = true;
    const streamed = { ...assistantMessage, id: "streaming" } as Message;
    const view = await render(
      <MessageBubble
        message={streamed}
        isGenerating
        liveContent="x = 4"
        streamStatus="checking"
        streamStatusStartedAt={99}
      />,
    );
    expect(view.queryByTestId("typing-indicator-checking")).toBeNull();
    expect(view.getByTestId("progress-checking").props.children).toBe("99");
  });

  // 2026-11-09: "where is Ethiopia" showed "finding a photo", then the reply came without one.
  it("holds the photo's place above a saved reply whose photo is still on its way", async () => {
    const pending = { ...assistantMessage, photo_pending_until: Date.now() + 20_000 } as Message;
    const view = await render(<MessageBubble message={pending} />);
    expect(view.getByTestId("answer-photo-placeholder")).toBeTruthy();
    // The photo came (or none did): the reply no longer waits for one.
    await view.rerender(<MessageBubble message={assistantMessage} />);
    expect(view.queryByTestId("answer-photo-placeholder")).toBeNull();
  });

  it("shows no progress once the reply has settled", async () => {
    mockHasContent = true;
    const view = await render(
      <MessageBubble message={assistantMessage} streamStatus="checking" />,
    );
    expect(view.queryByTestId("progress-checking")).toBeNull();
  });
});

// A message opened from search or a link is marked by a band of the accent behind its row,
// deeper than the sent bubble's light tint, so that bubble still shows on it.
describe("MessageBubble highlight", () => {
  it("lays an accent band behind a highlighted message's row, and none otherwise", async () => {
    const view = await render(<MessageBubble message={userMessage} highlighted />);
    const row = () => view.getByTestId("message-author").parent;
    expect(row()).toHaveStyle({ backgroundColor: withAlpha("#36f", 0.16) });
    await view.rerender(<MessageBubble message={userMessage} />);
    expect(StyleSheet.flatten(row()?.props.style).backgroundColor).toBeUndefined();
  });
});

describe("MessageBubble copy feedback timers", () => {
  beforeEach(() => {
    jest.clearAllMocks();
    mockShowLiveClock = false;
    jest.useFakeTimers();
  });

  afterEach(() => {
    jest.useRealTimers();
  });

  it("leaves a sent message's photo, file and link buttons reachable by a screen reader", async () => {
    // iOS reads an accessible view as one element: a button inside it is never reached.
    const view = await render(<MessageBubble message={userMessage} />);
    const wrappers: string[] = [];
    for (let node = view.getByText("User message").parent; node; node = node.parent) {
      if (node.props.accessible === true) wrappers.push(String(node.props.testID ?? node.type));
    }
    expect(wrappers).toEqual([]);
    expect(view.getByA11yHint("chat.user_message_actions_hint")).toBeTruthy();
  });

  it("tells a screen reader who wrote each message, first", async () => {
    const sent = await render(<MessageBubble message={userMessage} />);
    const label = sent.getByTestId("message-author");
    expect(label).toHaveTextContent("chat.author_you");
    // Never seen: one transparent pixel at the row's start.
    expect(label.props.style).toMatchObject({ position: "absolute", width: 1, height: 1, color: "transparent" });
    await sent.unmount();

    const reply = await render(<MessageBubble message={assistantMessage} />);
    expect(reply.getByTestId("message-author")).toHaveTextContent("chat.author_recall");
  });

  it("opens a sent message's actions with the long-press tap every menu uses", async () => {
    const view = await render(<MessageBubble message={userMessage} />);
    await fireEvent(view.getByA11yHint("chat.user_message_actions_hint"), "longPress");
    expect(view.getByLabelText("common.copy")).toBeTruthy();
    expect(tap).toHaveBeenCalledTimes(1);
    expect(selection).not.toHaveBeenCalled();
  });

  it("cleans up the user copy reset timer on unmount", async () => {
    const clearSpy = jest.spyOn(globalThis, "clearTimeout");
    const view = await render(<MessageBubble message={userMessage} />);
    await fireEvent(
      view.getByA11yHint("chat.user_message_actions_hint"),
      "longPress",
    );

    await fireEvent.press(view.getByLabelText("common.copy"));
    await act(async () => {
      await Promise.resolve();
    });
    expect(Clipboard.setStringAsync).toHaveBeenCalledWith("User message");
    expect(view.getByTestId("icon-check")).toBeTruthy();

    await act(async () => {
      view.unmount();
    });
    expect(clearSpy).toHaveBeenCalled();
    clearSpy.mockRestore();
  });

  it("cleans up the assistant copy reset timer on unmount", async () => {
    const clearSpy = jest.spyOn(globalThis, "clearTimeout");
    const view = await render(
      <MessageBubble
        message={assistantMessage}
        isLastAssistant
        onFeedback={jest.fn()}
      />,
    );

    await fireEvent.press(view.getByLabelText("common.copy"));
    await act(async () => {
      await Promise.resolve();
    });
    expect(Clipboard.setStringAsync).toHaveBeenCalledWith("Assistant reply");
    expect(view.getByTestId("icon-check")).toBeTruthy();

    await act(async () => {
      view.unmount();
    });
    expect(clearSpy).toHaveBeenCalled();
    clearSpy.mockRestore();
  });

  it.each([
    ["up", "icon-thumbs-up", "#0a0"],
    ["down", "icon-thumbs-down", "#f00"],
  ] as const)("fills a %s rating green for good, red for bad", async (feedback, icon, color) => {
    const view = await render(<MessageBubble message={{ ...assistantMessage, feedback } as Message} />);
    expect(view.getByTestId(icon).props.accessibilityHint).toBe(color);
  });

  it("tells a screen reader which rating is on and that a reply is being read", async () => {
    const rated = { ...assistantMessage, feedback: "up" } as Message;
    const view = await render(<MessageBubble message={rated} />);
    expect(view.getByLabelText("chat.thumbs_up_a11y").props.accessibilityState).toMatchObject({ selected: true });
    expect(view.getByLabelText("chat.thumbs_down_a11y").props.accessibilityState).toMatchObject({ selected: false });

    mockReading = new Promise(() => {});
    expect(view.getByLabelText("chat.read_aloud_a11y").props.accessibilityState).toMatchObject({ selected: false });
    await fireEvent.press(view.getByLabelText("chat.read_aloud_a11y"));
    expect(view.getByLabelText("chat.read_aloud_a11y").props.accessibilityState).toMatchObject({ selected: true });
  });

  describe("read aloud", () => {
    afterEach(() => {
      mockAuthUser = null;
    });

    it("reads with the phone's own voice when the plan has no read-aloud", async () => {
      mockAuthUser = { plan: "free", features: ["image_generation"], locale: "en" };
      const view = await render(<MessageBubble message={assistantMessage} />);
      await fireEvent.press(view.getByLabelText("chat.read_aloud_a11y"));
      const options = jest.mocked(readReplyAloud).mock.calls.at(-1)?.[3];
      expect(options).toEqual({ token: null, preferCloud: false, voice: null, onDeviceVoice: expect.any(Function), onPlanRefused: expect.any(Function) });
    });

    it("uses the natural voice on a plan that includes read-aloud", async () => {
      mockAuthUser = {
        plan: "pro",
        features: ["all_models", "image_generation", "speech_transcription", "speech_tts"],
        locale: "en",
        reply_voice: "am_puck",
      };
      const view = await render(<MessageBubble message={assistantMessage} />);
      await fireEvent.press(view.getByLabelText("chat.read_aloud_a11y"));
      const options = jest.mocked(readReplyAloud).mock.calls.at(-1)?.[3];
      // The reply voice picked keys the clips kept for a reply: one changed since is asked for
      // anew.
      expect(options).toEqual({ token: "token", preferCloud: true, voice: "am_puck", onDeviceVoice: expect.any(Function), onPlanRefused: expect.any(Function) });
    });

    it("says in one translated line when the phone's own voice takes over for today", async () => {
      mockAuthUser = { plan: "pro", features: ["speech_tts"], locale: "en", reply_voice: null };
      mockFeedback = { error: jest.fn(), info: jest.fn() };
      const view = await render(<MessageBubble message={assistantMessage} />);
      await fireEvent.press(view.getByLabelText("chat.read_aloud_a11y"));
      const options = jest.mocked(readReplyAloud).mock.calls.at(-1)?.[3];
      await act(async () => options?.onDeviceVoice?.());
      expect(mockFeedback.info).toHaveBeenCalledWith("chat.read_aloud_device_voice");
      expect(mockFeedback.error).not.toHaveBeenCalled();
    });

    // A stale plan (a Pro that lapsed elsewhere): the phone's voice reads, and the account is
    // read again, so the next reading asks for no voice the plan lacks.
    it("reads the account again when the server says the plan has no natural voice", async () => {
      mockAuthUser = { plan: "pro", features: ["speech_tts"], locale: "en", reply_voice: null };
      const reread = jest.fn();
      const view = await render(
        <ProfileRereadContext.Provider value={reread}>
          <MessageBubble message={assistantMessage} />
        </ProfileRereadContext.Provider>,
      );
      await fireEvent.press(view.getByLabelText("chat.read_aloud_a11y"));
      const options = jest.mocked(readReplyAloud).mock.calls.at(-1)?.[3];
      await act(async () => options?.onPlanRefused?.());
      expect(reread).toHaveBeenCalledWith(PLANS_PROFILE_STALE_MS);
    });

    it("keeps reading when the reply leaves the screen; the player over the composer stops it", async () => {
      mockReading = new Promise(() => {});
      const view = await render(<MessageBubble message={assistantMessage} />);
      await fireEvent.press(view.getByLabelText("chat.read_aloud_a11y"));
      expect(readReplyAloud).toHaveBeenCalledTimes(1);
      await act(async () => {
        view.unmount();
      });
      expect(stopReadingAloud).not.toHaveBeenCalled();
    });

    it("shows a reused row the state of its own reply", async () => {
      mockReading = new Promise(() => {});
      const view = await render(<MessageBubble message={assistantMessage} />);
      await fireEvent.press(view.getByLabelText("chat.read_aloud_a11y"));
      await view.rerender(
        <MessageBubble message={{ ...assistantMessage, id: "assistant-2" }} />,
      );
      // The reused row is not the Stop of the reply it showed before: it starts its own.
      expect(view.getByLabelText("chat.read_aloud_a11y").props.accessibilityState).toMatchObject({
        selected: false,
      });
      await fireEvent.press(view.getByLabelText("chat.read_aloud_a11y"));
      expect(jest.mocked(readReplyAloud).mock.calls.at(-1)?.[0]).toBe("assistant-2");
      expect(stopReadingAloud).not.toHaveBeenCalled();
    });

    it("offers Retry when a reading stops short, which goes on from the clip not heard", async () => {
      mockAuthUser = { plan: "pro", features: ["speech_tts"], locale: "en", reply_voice: null };
      mockFeedback = { error: jest.fn(), info: jest.fn() };
      const resume = { chunk: 2, leadHash: "h", reading: { alias: "speech-tts-kokoro-model", language: "en" } };
      mockReading = Promise.resolve({ ok: false, reason: "cut", resume });
      const view = await render(<MessageBubble message={assistantMessage} />);
      await fireEvent.press(view.getByLabelText("chat.read_aloud_a11y"));
      expect(mockFeedback.error).toHaveBeenCalledWith("chat.read_aloud_rest_failed", {
        action: { label: "common.retry", onPress: expect.any(Function) },
      });

      mockReading = Promise.resolve({ ok: true });
      const [, { action }] = mockFeedback.error.mock.calls[0] as [string, { action: { onPress: () => void } }];
      await act(async () => action.onPress());
      expect(readReplyAloud).toHaveBeenCalledTimes(2);
      expect(jest.mocked(readReplyAloud).mock.calls[1]?.[3]).toMatchObject({ resume });
      mockFeedback = null;
    });

    // Review: a clip refused for this minute (`speech_rate_limited`) was worded as the day's
    // limit, renewing at midnight.
    it("words a reading refused for this minute as a short wait, with Retry from the clip not heard", async () => {
      mockAuthUser = { plan: "pro", features: ["speech_tts"], locale: "en", reply_voice: null };
      mockFeedback = { error: jest.fn(), info: jest.fn() };
      const resume = { chunk: 3, leadHash: "h", reading: { alias: "speech-tts-kokoro-model", language: "en" } };
      mockReading = Promise.resolve({ ok: false, reason: "rate_limited", resume });
      const view = await render(<MessageBubble message={assistantMessage} />);
      await fireEvent.press(view.getByLabelText("chat.read_aloud_a11y"));
      expect(mockFeedback.error).toHaveBeenCalledWith("common.rate_limited", {
        action: { label: "common.retry", onPress: expect.any(Function) },
      });

      mockReading = Promise.resolve({ ok: true });
      const [, { action }] = mockFeedback.error.mock.calls[0] as [string, { action: { onPress: () => void } }];
      await act(async () => action.onPress());
      expect(jest.mocked(readReplyAloud).mock.calls.at(-1)?.[3]).toMatchObject({ resume });
      mockFeedback = null;
    });

    it("stops its own reading when pressed again", async () => {
      mockReading = new Promise(() => {});
      const view = await render(<MessageBubble message={assistantMessage} />);
      await fireEvent.press(view.getByLabelText("chat.read_aloud_a11y"));
      await fireEvent.press(view.getByLabelText("chat.read_aloud_a11y"));
      expect(stopReadingAloud).toHaveBeenCalledTimes(1);
      expect(view.getByLabelText("chat.read_aloud_a11y").props.accessibilityState).toMatchObject({
        selected: false,
      });
    });
  });

  it("dispatches live clocks through the lazy rich boundary", async () => {
    mockShowLiveClock = true;
    const view = await render(<MessageBubble message={assistantMessage} />);
    expect(view.getByTestId("lazy-message-clock")).toHaveTextContent(
      "America/New_York",
    );
  });
});

describe("MessageBubble markdown presentation", () => {
  afterEach(() => {
    mockMarkdownPresented = false;
  });

  it("hands a reply the server presented to the renderer as presented", async () => {
    mockMarkdownPresented = true;
    const view = await render(<MessageBubble message={assistantMessage} />);
    expect(view.getByTestId("markdown-presented")).toBeTruthy();
  });

  it("leaves other replies for the phone to present", async () => {
    const view = await render(<MessageBubble message={assistantMessage} />);
    expect(view.getByTestId("markdown")).toBeTruthy();
  });
});

describe("MessageBubble footer under a cut-short reply", () => {
  it.each([
    [{ generationStopped: true }, "chat.generation_stopped"],
    // Saved with the reply, so a reopened chat still says it was stopped.
    [{ completion: "user_stop" as const }, "chat.generation_stopped"],
    // The server cut it off (out of room, or the model failed partway): not the user's Stop.
    [{ completion: "interrupted" as const }, "chat.reply_cut_off"],
    [{ generationStopped: true, completion: "interrupted" as const }, "chat.reply_cut_off"],
    [{ replyNotSaved: true }, "chat.reply_not_saved"],
  ])("says what happened to a reply marked %o", async (mark, label) => {
    const view = await render(<MessageBubble message={{ ...assistantMessage, ...mark }} />);
    expect(view.getByText(label)).toBeTruthy();
  });

  const cutOff = { ...assistantMessage, completion: "interrupted" as const };

  function inChat(ui: React.ReactElement, send: (text: string) => Promise<boolean>, busy = false) {
    return <ClarifyActionsProvider send={send} busy={busy}>{ui}</ClarifyActionsProvider>;
  }

  it("offers Continue under the newest cut-off reply, sent as the user's message", async () => {
    const send = jest.fn(async () => true);
    const view = await render(inChat(<MessageBubble message={cutOff} isLastAssistant />, send));
    await act(async () => {
      fireEvent.press(view.getByTestId("reply-continue"));
    });
    expect(send).toHaveBeenCalledWith("chat.continue_reply");
    // Sent once: the button goes.
    expect(view.queryByTestId("reply-continue")).toBeNull();
  });

  it.each([
    ["refused (offline)", async () => false],
    ["failed", async (): Promise<boolean> => Promise.reject(new Error("socket"))],
  ])("keeps Continue when the send was %s", async (_label, refuse) => {
    const send = jest.fn(refuse);
    const view = await render(inChat(<MessageBubble message={cutOff} isLastAssistant />, send));
    await act(async () => {
      fireEvent.press(view.getByTestId("reply-continue"));
    });
    expect(view.getByTestId("reply-continue")).toBeTruthy();
  });

  it.each([
    ["an older reply", cutOff, false],
    ["a reply the user stopped", { ...assistantMessage, completion: "user_stop" as const }, true],
  ])("offers no Continue under %s", async (_label, message, latest) => {
    const send = jest.fn(async () => true);
    const view = await render(
      inChat(<MessageBubble message={message} isLastAssistant={latest} />, send),
    );
    expect(view.queryByTestId("reply-continue")).toBeNull();
  });

  it("offers no Continue once a message was sent after the reply", async () => {
    const send = jest.fn(async () => true);
    const view = await render(
      inChat(<MessageBubble message={cutOff} isLastAssistant nextUserText="Continue" />, send),
    );
    expect(view.queryByTestId("reply-continue")).toBeNull();
    expect(view.getByText("chat.reply_cut_off")).toBeTruthy();
  });

  it("offers no Continue outside a chat (no send path)", async () => {
    const view = await render(<MessageBubble message={cutOff} isLastAssistant />);
    expect(view.queryByTestId("reply-continue")).toBeNull();
  });

  it("says nothing under a whole, saved reply", async () => {
    const view = await render(<MessageBubble message={assistantMessage} />);
    expect(view.queryByText("chat.generation_stopped")).toBeNull();
    expect(view.queryByText("chat.reply_not_saved")).toBeNull();
  });
});
