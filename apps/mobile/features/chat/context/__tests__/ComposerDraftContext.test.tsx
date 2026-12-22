import React from "react";
import { Pressable, Text } from "react-native";
import { act, fireEvent, render } from "@testing-library/react-native";

import {
  ComposerDraftProvider,
  useComposerDraftApi,
  useComposerDraftActivity,
  useComposerDraftValueOptional,
} from "@/features/chat/context/ComposerDraftContext";
import { resetComposerDraftsForAccount } from "@/features/chat/model/composerDraftReset";

function ValueProbe() {
  const draft = useComposerDraftValueOptional();
  return <Text testID="draft">{draft?.input ?? ""}</Text>;
}

function ApiProbe({ onRender }: { onRender: () => void }) {
  React.useLayoutEffect(onRender);
  const { setInput } = useComposerDraftApi();
  return (
    <Pressable testID="set" onPress={() => setInput("hello")}>
      <Text>set</Text>
    </Pressable>
  );
}

function ActivityProbe() {
  const active = useComposerDraftActivity();
  return <Text testID="activity">{active ? "active" : "empty"}</Text>;
}

function TypingProbe() {
  const { setInput, typeInput, noteFieldFocused, switchThread } = useComposerDraftApi();
  return (
    <>
      <Pressable testID="focus" onPress={noteFieldFocused} />
      <Pressable testID="switch" onPress={() => switchThread("other-chat")} />
      <Pressable testID="first" onPress={() => typeInput("im")} />
      <Pressable testID="type" onPress={() => typeInput("im in indianapolis")} />
      <Pressable testID="send" onPress={() => setInput("")} />
      <Pressable testID="echo" onPress={() => typeInput("I\u2019m in Indianapolis")} />
      <Pressable testID="new" onPress={() => typeInput("h")} />
    </>
  );
}

describe("ComposerDraftContext", () => {
  // An offline-blocked send retries only while its draft is untouched: typing, even back to the
  // same words, is a new edit the screen reads off this count.
  it("counts every edit of the draft, one that types it back to its words included", async () => {
    const seen = jest.fn<void, [ReturnType<typeof useComposerDraftApi>]>();
    function RevisionProbe() {
      const api = useComposerDraftApi();
      React.useLayoutEffect(() => seen(api));
      return null;
    }
    await act(async () => render(<ComposerDraftProvider><RevisionProbe /></ComposerDraftProvider>));
    const api = () => seen.mock.calls.at(-1)![0];
    const revision = () => api().editRevision.current;
    await act(async () => api().typeInput("Draft"));
    const typed = revision();
    await act(async () => api().typeInput("Draftx"));
    expect(revision()).toBeGreaterThan(typed);
    const edited = revision();
    await act(async () => api().typeInput("Draft"));
    expect(revision()).toBeGreaterThan(edited);
  });

  it("drops autocorrect giving a sent message back, then takes typing again", async () => {
    const now = jest.spyOn(Date, "now").mockReturnValue(10_000);
    const view = await act(async () =>
      render(
        <ComposerDraftProvider>
          <ValueProbe />
          <TypingProbe />
        </ComposerDraftProvider>,
      ),
    );
    const draft = () => view.getByTestId("draft").props.children;
    await act(async () => fireEvent.press(view.getByTestId("type")));
    await act(async () => fireEvent.press(view.getByTestId("send")));
    // The keyboard commits its correction of the cleared text as it goes down.
    now.mockReturnValue(10_150);
    await act(async () => fireEvent.press(view.getByTestId("echo")));
    expect(draft()).toBe("");
    // The next message typed is kept.
    now.mockReturnValue(12_000);
    await act(async () => fireEvent.press(view.getByTestId("new")));
    expect(draft()).toBe("h");
    now.mockRestore();
  });

  // Review of 2026-12-20: the filter stayed armed after the field took focus again, and a
  // thread switch armed it with the last chat's draft, so the next message's first key (a
  // whole word of the cleared text) vanished.
  it.each([
    ["the field took focus again after a send", ["type", "send", "focus"]],
    ["the chat switched away from an unsent draft", ["type", "switch"]],
  ])("takes typing at once when %s", async (_label, steps) => {
    const now = jest.spyOn(Date, "now").mockReturnValue(10_000);
    const view = await act(async () =>
      render(
        <ComposerDraftProvider>
          <ValueProbe />
          <TypingProbe />
        </ComposerDraftProvider>,
      ),
    );
    for (const step of steps) await act(async () => fireEvent.press(view.getByTestId(step)));
    now.mockReturnValue(10_300);
    await act(async () => fireEvent.press(view.getByTestId("first")));
    expect(view.getByTestId("draft").props.children).toBe("im");
    now.mockRestore();
  });

  it("updates the value subscriber without re-rendering the api subscriber", async () => {
    const onRender = jest.fn();
    const view = await act(async () =>
      render(
        <ComposerDraftProvider>
          <ValueProbe />
          <ApiProbe onRender={onRender} />
        </ComposerDraftProvider>,
      ),
    );
    const afterMount = onRender.mock.calls.length;
    expect(view.getByTestId("draft").props.children).toBe("");

    await act(async () => {
      fireEvent.press(view.getByTestId("set"));
    });

    expect(view.getByTestId("draft").props.children).toBe("hello");
    expect(onRender).toHaveBeenCalledTimes(afterMount);
  });

  it("exposes empty-to-typing activity for home content", async () => {
    const view = await act(async () =>
      render(
        <ComposerDraftProvider>
          <ActivityProbe />
          <ApiProbe onRender={() => undefined} />
        </ComposerDraftProvider>,
      ),
    );
    expect(view.getByTestId("activity").props.children).toBe("empty");

    await act(async () => {
      fireEvent.press(view.getByTestId("set"));
    });
    expect(view.getByTestId("activity").props.children).toBe("active");
  });

  it("restores a saved draft when switching back to a thread", async () => {
    function SwitchProbe() {
      const { setInput, switchThread } = useComposerDraftApi();
      return (
        <>
          <Pressable testID="type-new" onPress={() => setInput("from new")}>
            <Text>type</Text>
          </Pressable>
          <Pressable testID="to-b" onPress={() => switchThread("b")}>
            <Text>b</Text>
          </Pressable>
          <Pressable testID="type-b" onPress={() => setInput("from b")}>
            <Text>type b</Text>
          </Pressable>
          <Pressable testID="to-new" onPress={() => switchThread("new")}>
            <Text>new</Text>
          </Pressable>
        </>
      );
    }

    const view = await act(async () =>
      render(
        <ComposerDraftProvider>
          <ValueProbe />
          <SwitchProbe />
        </ComposerDraftProvider>,
      ),
    );

    await act(async () => {
      fireEvent.press(view.getByTestId("type-new"));
    });
    expect(view.getByTestId("draft").props.children).toBe("from new");

    await act(async () => {
      fireEvent.press(view.getByTestId("to-b"));
    });
    expect(view.getByTestId("draft").props.children).toBe("");

    await act(async () => {
      fireEvent.press(view.getByTestId("type-b"));
    });
    await act(async () => {
      fireEvent.press(view.getByTestId("to-new"));
    });
    expect(view.getByTestId("draft").props.children).toBe("from new");
  });

  it("clears the visible draft and stored threads on session reset", async () => {
    function ResetProbe() {
      const { setInput, switchThread, resetForNewSession } = useComposerDraftApi();
      return (
        <>
          <Pressable testID="type-new" onPress={() => setInput("account A secret")}>
            <Text>type</Text>
          </Pressable>
          <Pressable testID="to-b" onPress={() => switchThread("b")}>
            <Text>b</Text>
          </Pressable>
          <Pressable testID="reset" onPress={() => resetForNewSession()}>
            <Text>reset</Text>
          </Pressable>
          <Pressable testID="to-new" onPress={() => switchThread("new")}>
            <Text>new</Text>
          </Pressable>
        </>
      );
    }

    const view = await act(async () =>
      render(
        <ComposerDraftProvider>
          <ValueProbe />
          <ResetProbe />
        </ComposerDraftProvider>,
      ),
    );

    await act(async () => {
      fireEvent.press(view.getByTestId("type-new"));
    });
    await act(async () => {
      fireEvent.press(view.getByTestId("to-b"));
    });
    await act(async () => {
      fireEvent.press(view.getByTestId("reset"));
    });
    expect(view.getByTestId("draft").props.children).toBe("");

    await act(async () => {
      fireEvent.press(view.getByTestId("to-new"));
    });
    expect(view.getByTestId("draft").props.children).toBe("");
  });

  it("does not stash the live draft when reset and switchThread run in the same tick", async () => {
    function Probe() {
      const { setInput, switchThread, resetForNewSession } = useComposerDraftApi();
      return (
        <>
          <Pressable testID="type" onPress={() => setInput("account A secret")}>
            <Text>type</Text>
          </Pressable>
          <Pressable
            testID="reset-then-switch"
            onPress={() => {
              resetForNewSession();
              switchThread("chat-b");
            }}
          >
            <Text>reset then switch</Text>
          </Pressable>
          <Pressable testID="to-new" onPress={() => switchThread("new")}>
            <Text>new</Text>
          </Pressable>
        </>
      );
    }

    const view = await act(async () =>
      render(
        <ComposerDraftProvider>
          <ValueProbe />
          <Probe />
        </ComposerDraftProvider>,
      ),
    );

    await act(async () => {
      fireEvent.press(view.getByTestId("type"));
    });
    await act(async () => {
      fireEvent.press(view.getByTestId("reset-then-switch"));
    });
    expect(view.getByTestId("draft").props.children).toBe("");

    await act(async () => {
      fireEvent.press(view.getByTestId("to-new"));
    });
    expect(view.getByTestId("draft").props.children).toBe("");
  });

  it("clears drafts when sign-out broadcasts a reset", async () => {
    const view = await act(async () =>
      render(
        <ComposerDraftProvider>
          <ValueProbe />
          <ApiProbe onRender={() => undefined} />
        </ComposerDraftProvider>,
      ),
    );
    await act(async () => {
      fireEvent.press(view.getByTestId("set"));
    });
    expect(view.getByTestId("draft").props.children).toBe("hello");
    await act(async () => {
      resetComposerDraftsForAccount();
    });
    expect(view.getByTestId("draft").props.children).toBe("");
  });
});
