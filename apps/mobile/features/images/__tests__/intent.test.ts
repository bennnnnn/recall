import { readImageTurn } from "@/features/images/intent";

const mockImageIntent = jest.fn();
jest.mock("@/lib/api", () => ({
  api: { imageIntent: (...args: unknown[]) => mockImageIntent(...args) },
}));

const IMAGE_ID = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee";

function verdict(fields: Partial<{
  subject: "math" | "physics" | "chemistry" | null;
  lookup_query: string | null;
  generate_prompt: string | null;
  revision: boolean;
  reference_attachment_ids: string[];
}>) {
  return {
    subject: null,
    lookup_query: null,
    generate_prompt: null,
    revision: false,
    reference_attachment_ids: [],
    ...fields,
  };
}

describe("readImageTurn", () => {
  const send = { text: "make it blue", chatId: "chat-1", imageAttached: false };

  beforeEach(() => mockImageIntent.mockReset());

  it("asks the server about the text, the chat and an attached image", async () => {
    mockImageIntent.mockResolvedValue(verdict({}));
    await readImageTurn("token", { text: "make it blue", chatId: null, imageAttached: true });
    expect(mockImageIntent).toHaveBeenCalledWith("token", {
      text: "make it blue",
      chat_id: null,
      image_attached: true,
    });
  });

  it("draws the server's prompt from the picture an edit starts from", async () => {
    mockImageIntent.mockResolvedValue(verdict({
      generate_prompt: "dog, blue",
      revision: true,
      reference_attachment_ids: [IMAGE_ID],
    }));
    await expect(readImageTurn("token", send)).resolves.toEqual({
      kind: "generate",
      prompt: "dog, blue",
      referenceIds: [IMAGE_ID],
    });
  });

  it("draws a new picture with no reference", async () => {
    mockImageIntent.mockResolvedValue(verdict({ generate_prompt: "fox" }));
    await expect(readImageTurn("token", { ...send, text: "draw a fox" })).resolves.toEqual({
      kind: "generate",
      prompt: "fox",
      referenceIds: [],
    });
  });

  it("sends a photo lookup as chat, where the server attaches the photo", async () => {
    mockImageIntent.mockResolvedValue(verdict({ lookup_query: "ear" }));
    await expect(readImageTurn("token", { ...send, text: "show me an ear" })).resolves.toEqual({ kind: "lookup" });
  });

  it.each([
    ["a maths, physics or chemistry turn", verdict({ subject: "chemistry" })],
    ["ordinary chat", verdict({})],
  ])("sends %s as chat", async (_label, answer) => {
    mockImageIntent.mockResolvedValue(answer);
    await expect(readImageTurn("token", send)).resolves.toEqual({ kind: "send" });
  });

  it.each([
    ["offline", new TypeError("Network request failed")],
    ["a server error", Object.assign(new Error("500"), { status: 500 })],
    ["a slow answer", Object.assign(new Error("Aborted"), { name: "AbortError" })],
  ])("sends as chat when the server cannot answer (%s)", async (_label, error) => {
    mockImageIntent.mockRejectedValue(error);
    await expect(readImageTurn("token", send)).resolves.toEqual({ kind: "send" });
  });
});
