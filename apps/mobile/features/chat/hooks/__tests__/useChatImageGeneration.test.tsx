import type React from "react";
import { act, renderHook } from "@testing-library/react-native";

import { useChatImageGeneration } from "@/features/chat/hooks/useChatImageGeneration";
import { api, type Message } from "@/lib/api";
import { ApiRequestError } from "@/lib/api/errorBody";
import { serverUnreachableError } from "@/lib/api/deadline";
import { AttachmentError } from "@/features/attachments/model/attachmentErrors";
import { uploadChatAttachment } from "@/features/attachments/model/attachments";
import i18n, { ensureLocale } from "@/lib/i18n";
import hi from "@/lib/i18n/hi.json";
import fixture from "../../../../../../docs/fixtures/error_codes.json";
import { reportFailure } from "@/lib/sentry";
import { registerConnectionCheck } from "@/lib/network/connectionLine";

jest.mock("@/lib/api", () => ({ api: { generateImage: jest.fn() } }));
jest.mock("@/lib/api/client", () => ({
  ApiRequestError: jest.requireActual("@/lib/api/errorBody").ApiRequestError,
}));
jest.mock("@/features/attachments/model/attachments", () => ({ uploadChatAttachment: jest.fn() }));
jest.mock("@/lib/haptics", () => ({ notifyWarning: jest.fn() }));
jest.mock("@/contexts/actionFeedbackCore", () => ({ useActionFeedbackOptional: () => null }));
jest.mock("@/lib/reportRecoverableError", () => ({ reportRecoverableError: jest.fn() }));
jest.mock("@/lib/sentry", () => ({ ...jest.requireActual("@/lib/sentry"), reportFailure: jest.fn() }));
// No account context unless a test reads the account again (the picture limit's re-read).
let mockRefreshUser: jest.Mock | null = null;
jest.mock("@/contexts/AuthContext", () => ({
  useAuthOptional: () => (mockRefreshUser ? { refreshUser: mockRefreshUser } : null),
}));
afterEach(() => {
  mockRefreshUser = null;
});

type Translate = (key: string) => string;

async function failedRow(
  isPaid: boolean,
  error: Error,
  t: Translate = (key) => key,
  reference?: { localUri: string; contentType: string; fileName: string; kind: "image" },
  onDayRefused?: () => void,
): Promise<Message | undefined> {
  (api.generateImage as jest.Mock).mockRejectedValueOnce(error);
  const updates: React.SetStateAction<Message[]>[] = [];
  const { result } = await renderHook(() => useChatImageGeneration({
    token: "tok",
    ensureChatId: async () => "chat",
    editThread: (update) => { updates.push(update); },
    streaming: false,
    isPaid,
    isOffline: false,
    onOpenUpgrade: jest.fn(),
    onDayRefused,
    onScrollToLatest: jest.fn(),
    newMessageCountRef: { current: 0 },
    t,
  }));
  await act(async () => {
    await result.current.submitPrompt({ prompt: "cat", userMessage: "Draw a cat", referenceAttachment: reference });
  });
  const rows = updates.reduce<Message[]>((list, update) => (typeof update === "function" ? update(list) : update), []);
  return rows.at(-1);
}

const refusal = (status: number, code: string, message: string) =>
  new ApiRequestError(status, JSON.stringify({ detail: { code, message } }));

it.each([
  [true, "chat.image_daily_limit_paid"],
  [false, "chat.image_daily_limit_free"],
])("names the picture's own limit, not the chat allowance (isPaid %p)", async (isPaid, message) => {
  const row = await failedRow(isPaid, refusal(429, "daily_limit", "Image limit."));
  // Retry would meet the same cap until tomorrow: the card offers none.
  expect(row).toMatchObject({ image_gen_failure: "failed", image_gen_error: message, image_gen_refused: true });
});

// A phone still holding a Pro that lapsed said "wait for tomorrow" to a Free account the server
// refused at Free's cap: the limit reads the account again and is worded by the server's plan.
it.each([
  ["a lapsed Pro", true, { plan: "free", features: ["image_generation"] }, "chat.image_daily_limit_free"],
  ["a Pro the phone has not seen yet", false, { plan: "pro", features: ["all_models", "image_generation"] }, "chat.image_daily_limit_paid"],
  ["an account it could not read", true, new Error("offline"), "chat.image_daily_limit_paid"],
])("words a picture limit by the plan the server holds (%s)", async (_label, held, read, message) => {
  mockRefreshUser = jest.fn(async () => {
    if (read instanceof Error) throw read;
    return read;
  });
  const row = await failedRow(held, refusal(429, "daily_limit", "Image limit."));
  expect(mockRefreshUser).toHaveBeenCalledTimes(1);
  expect(row).toMatchObject({ image_gen_error: message, image_gen_refused: true });
  // A read that failed is reported under its own area, never billing's sync (review of #2837).
  if (read instanceof Error) expect(reportFailure).toHaveBeenCalledWith("plan_reread", read);
  else expect(reportFailure).not.toHaveBeenCalled();
});

it("reads the account again for a picture limit only", async () => {
  mockRefreshUser = jest.fn(async () => null);
  await failedRow(true, refusal(422, "content_blocked", "Blocked."));
  expect(mockRefreshUser).not.toHaveBeenCalled();
});

it("offers no Retry for a picture the content rules refused", async () => {
  const row = await failedRow(true, refusal(422, "content_blocked", "Blocked."));
  expect(row).toMatchObject({ image_gen_error: "chat.image_content_blocked", image_gen_refused: true });
});

it.each([
  ["a provider failure", refusal(502, "upstream_failed", "Could not generate image")],
  ["a dropped connection", new Error("Network request failed")],
])("keeps Retry after %s", async (_label, error) => {
  const row = await failedRow(true, error);
  expect(row).toMatchObject({ image_gen_failure: "failed", image_gen_refused: undefined });
});

// The image service's 502 (modules/images/generation.py) showed its English on the card.
it("words a provider failure in the phone's language", async () => {
  const failed = fixture.image_upstream_failed;
  const row = await failedRow(false, refusal(failed.status, failed.detail.code, failed.detail.message));
  expect(row).toMatchObject({ image_gen_error: "chat.image_gen_failed", image_gen_refused: undefined });
});

// Audit 2026-12-04: pictures switched off on the server, or a request it could not use (its
// reference photos), showed the English ("Not available") with a Retry that failed again.
it.each(["image_not_available", "image_invalid"] as const)("words %s in the phone's language, with no Retry", async (name) => {
  const refused = fixture[name];
  const row = await failedRow(true, refusal(refused.status, refused.detail.code, refused.detail.message));
  expect(row).toMatchObject({ image_gen_error: "chat.image_gen_failed", image_gen_refused: true });
});

// Audit 2026-12-04: a picture refused at the account's own day's ceiling left Send on, and each
// send after it was refused again. The day is marked as a send refused there marks it.
it.each([true, false])("marks the day used up on a picture refused at the account's ceiling (paid %p)", async (isPaid) => {
  const onDayRefused = jest.fn();
  const row = await failedRow(isPaid, refusal(429, "user_spend_cap", "Daily usage limit reached."), undefined, undefined, onDayRefused);
  expect(onDayRefused).toHaveBeenCalledTimes(1);
  expect(row).toMatchObject({ image_gen_error: "chat.user_spend_cap", image_gen_refused: true });
});

it.each([
  ["the picture's own cap", refusal(429, "daily_limit", "Image limit.")],
  ["Recall's day", refusal(429, "spend_cap", "Paused.")],
  ["a provider failure", refusal(502, "upstream_failed", "Could not generate image")],
])("leaves Send alone after %s", async (_label, error) => {
  const onDayRefused = jest.fn();
  await failedRow(false, error, undefined, undefined, onDayRefused);
  expect(onDayRefused).not.toHaveBeenCalled();
});

// A failure on the phone with no words of its own: the picture's line, not "Couldn't get a reply".
it("says the picture failed for a local failure it has no words for", async () => {
  const row = await failedRow(false, new Error("socket hang up"));
  expect(row).toMatchObject({ image_gen_error: "chat.image_gen_failed" });
});

// No answer from Recall, or a reference photo the phone could not upload: the card showed the
// English as it came, in every language ("Could not reach the Recall server…",
// "ATTACHMENT_TOO_LARGE").
describe("a picture that failed before the API answered, on a Hindi phone", () => {
  let hindi: Translate;
  beforeAll(async () => {
    await ensureLocale("hi");
    hindi = i18n.getFixedT("hi");
  });
  afterAll(async () => { await ensureLocale("en"); });
  afterEach(() => { jest.mocked(api.generateImage).mockReset(); });

  it.each([
    ["a refresh past its deadline", serverUnreachableError()],
    ["no connection", new TypeError("Network request failed")],
  ])("says it got no answer (%s) in Hindi, with Retry", async (_label, error) => {
    const row = await failedRow(false, error, hindi);
    expect(row).toMatchObject({ image_gen_error: hi["common.unreachable"], image_gen_refused: undefined });
  });

  // Review of #3145: no answer and no connection says the phone is offline.
  it("says it is offline when the connection check finds none, in Hindi", async () => {
    const unregister = registerConnectionCheck(async () => "no_internet");
    try {
      const row = await failedRow(false, new TypeError("Network request failed"), hindi);
      expect(row).toMatchObject({ image_gen_error: hi["common.offline_try_again"], image_gen_refused: undefined });
    } finally {
      unregister();
    }
  });

  // The day's spend cap (modules/images/generation.py): its English showed on the card.
  it("says the picture's spend cap in Hindi, with Retry", async () => {
    const capped = fixture.image_spend_cap;
    const row = await failedRow(false, refusal(capped.status, capped.detail.code, capped.detail.message), hindi);
    expect(row).toMatchObject({ image_gen_error: hi["chat.image_spend_cap"], image_gen_refused: undefined });
  });

  it("names a reference photo that was too large in Hindi", async () => {
    jest.mocked(uploadChatAttachment).mockRejectedValueOnce(new AttachmentError("too_large"));
    const photo = { localUri: "file://ref.jpg", contentType: "image/jpeg", fileName: "ref.jpg", kind: "image" as const };
    const row = await failedRow(false, new Error("unused"), hindi, photo);
    expect(row).toMatchObject({ image_gen_error: hi["chat.attach_too_large"].replace("{{limit}}", "10") });
  });
});
