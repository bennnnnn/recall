import {
  IMAGE_GEN_FAILED_ASSISTANT_ID,
  IMAGE_GEN_PENDING_ASSISTANT_ID,
} from "@/features/images/model/imageGenMessages";
import {
  applyImageGenFailure,
  applyImageGenSuccess,
  applyImageGenPending,
  imageGenUserBubble,
} from "@/features/images/model/imageGenTurn";
import type { Message } from "@/lib/api";

function row(id: string, role: Message["role"], content: string): Message {
  return {
    id,
    role,
    content,
    model: null,
    created_at: "2026-01-01T00:00:00.000Z",
  };
}

describe("imageGenUserBubble", () => {
  it("keeps the words the user typed", () => {
    expect(imageGenUserBubble("create a cat image", "cat")).toBe("create a cat image");
  });

  it("does not rewrite to Generate image: prefix", () => {
    expect(imageGenUserBubble("create a cat image", "cat")).not.toMatch(/^Generate image:/i);
  });
});

describe("image gen failure card", () => {
  const pending = [
    row("local-img-1", "user", "create a cat image"),
    row(IMAGE_GEN_PENDING_ASSISTANT_ID, "assistant", ""),
  ];

  it("keeps the user bubble and marks the assistant canceled", () => {
    const next = applyImageGenFailure(pending, "canceled");
    expect(next[0]?.content).toBe("create a cat image");
    expect(next[1]?.id).toBe(IMAGE_GEN_FAILED_ASSISTANT_ID);
    expect(next[1]?.image_gen_failure).toBe("canceled");
  });

  it("restores the pending card for retry", () => {
    const failed = applyImageGenFailure(pending, "failed", "Couldn't create the image");
    const next = applyImageGenPending(failed, {
      priorUserId: "local-img-1", optimisticUserId: "local-img-1", userContent: "create a cat image",
      createdAt: "2026-01-01T00:05:00.000Z",
    });
    expect(next[1]?.created_at).toBe("2026-01-01T00:05:00.000Z");
    expect(next[0]?.content).toBe("create a cat image");
    expect(next[1]?.id).toBe(IMAGE_GEN_PENDING_ASSISTANT_ID);
    expect(next[1]?.image_gen_failure).toBeUndefined();
  });
});

it("adopts the composer's metadata and replaces only the old image attempt", () => {
  const older = row("older", "assistant", "Earlier reply");
  const adopted = { ...row("composer-1", "user", "Original words"), model: "smart-chat" };
  const messages = [older, row("old-retry", "user", "Old picture"), row(IMAGE_GEN_FAILED_ASSISTANT_ID, "assistant", ""), adopted];
  const next = applyImageGenPending(messages, {
    adoptedId: adopted.id, priorUserId: "old-retry", optimisticUserId: adopted.id,
    userContent: "Draw a cat", createdAt: "2026-12-16T00:00:00.000Z",
  });
  expect(next).toEqual([
    older, { ...adopted, content: "Draw a cat" },
    expect.objectContaining({ id: IMAGE_GEN_PENDING_ASSISTANT_ID, role: "assistant" }),
  ]);
  expect(adopted.content).toBe("Original words");
  expect(messages).toHaveLength(4);
});

describe("image gen success", () => {
  const saved = [row("saved-user", "user", "create a cat image"), row("saved-image", "assistant", "image")];

  it("puts the saved turn where the painted one was", () => {
    const painted = [row("older", "user", "hi"), row("local-img-1", "user", "create a cat image"),
      row(IMAGE_GEN_PENDING_ASSISTANT_ID, "assistant", "")];
    expect(applyImageGenSuccess(painted, "local-img-1", saved).map((r) => r.id)).toEqual(["older", "saved-user", "saved-image"]);
  });

  // 2026-11-01: back in its chat, the page read on return already held the saved turn.
  it("keeps one copy when the chat's page already holds the saved turn", () => {
    expect(applyImageGenSuccess(saved, "local-img-1", saved).map((r) => r.id)).toEqual(["saved-user", "saved-image"]);
  });
});
