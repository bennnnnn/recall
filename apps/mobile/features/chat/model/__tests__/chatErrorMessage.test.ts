import { refusalCode, resolveChatError, resolvePictureRefusal } from "@/features/chat/model/errorMessage";
import i18n, { ensureLocale } from "@/lib/i18n";
import hi from "@/lib/i18n/hi.json";

describe("chatErrorMessage", () => {
  const t = (key: string) => key;

  it("maps known error codes to i18n", () => {
    expect(resolveChatError({ message: "", code: "busy", isPaid: false, t })).toEqual({
      kind: "busy",
      message: "chat.busy",
    });
    expect(
      resolveChatError({ message: "", code: "model_unavailable", isPaid: false, t }),
    ).toEqual({
      kind: "model_unavailable",
      message: "chat.model_unavailable",
    });
    // The server's English named an internal alias ("Unknown or unavailable model: glm-5.2").
    expect(
      resolveChatError({
        message: "Unknown or unavailable model: glm-5.2",
        code: "unknown_model",
        isPaid: false,
        t,
      }),
    ).toEqual({ kind: "model_unavailable", message: "chat.unknown_model" });
  });

  it("distinguishes an unsaved send from an active reply's busy notice", () => {
    expect(resolveChatError({ message: "Still saving", code: "send_rejected", isPaid: false, t })).toEqual({
      kind: "send_rejected",
      message: "chat.send_rejected",
    });
  });

  // No answer in time is not a refusal: the message may have been saved, and must not say it wasn't.
  it("says an unconfirmed send may have arrived, not that it was not sent", () => {
    expect(resolveChatError({ message: "No answer", code: "send_uncertain", isPaid: false, t })).toEqual({
      kind: "send_rejected",
      message: "chat.delivery_uncertain",
    });
  });

  it("names the plan's limit by code, never by the English", () => {
    expect(
      resolveChatError({ message: "Reworded limit.", code: "quota_exceeded", isPaid: false, t }),
    ).toEqual({ kind: "quota", message: "chat.quota_exceeded_free", outOfMessages: true });
    expect(
      resolveChatError({ message: "Image limit.", code: "daily_limit", isPaid: true, t }).message,
    ).toBe("chat.quota_exceeded_pro");
    // The words alone are not a code: a spend-cap message is not an upgrade prompt.
    expect(
      resolveChatError({ message: "You've used up today's free limit.", isPaid: false, t }).kind,
    ).toBe("generic");
  });

  it("says a picture's own limit, with an upgrade only where the plan can buy more", () => {
    expect(refusalCode("daily_limit", "image_generation")).toBe("image_daily_limit");
    expect(refusalCode("daily_limit", "speech_transcription")).toBe("daily_limit");
    expect(refusalCode("busy", undefined)).toBe("busy");
    expect(resolveChatError({ message: "x", code: "image_daily_limit", isPaid: false, t })).toEqual({
      kind: "quota",
      message: "chat.image_daily_limit_free",
    });
    expect(resolveChatError({ message: "x", code: "image_daily_limit", isPaid: true, t })).toEqual({
      kind: "notice",
      message: "chat.image_daily_limit_paid",
    });
  });

  it("says a refused picture is the content rules, with nothing to retry", () => {
    expect(resolveChatError({ message: "Blocked.", code: "content_blocked", isPaid: false, t })).toEqual({
      kind: "notice",
      message: "chat.image_content_blocked",
    });
  });

  // The socket's frames for a turn the spend gate refused: the server's English showed in
  // every language. Redis down at the spend read sent spend_cap too ("Recall is at capacity
  // for today… Try again after midnight UTC.").
  it("says the day's spend cap in the phone's language, and an outage as Recall unavailable", () => {
    const capacity = "Raylem is at capacity for today, so new messages are paused for everyone.";
    expect(resolveChatError({ message: capacity, code: "spend_cap", isPaid: false, t })).toEqual({
      kind: "notice",
      message: "chat.spend_cap",
    });
    // A picture turn's cap names its feature: the picture is paused, not every message.
    expect(refusalCode("spend_cap", "image_generation")).toBe("image_spend_cap");
    expect(refusalCode("spend_cap", undefined)).toBe("spend_cap");
    const picture = "Image generation is temporarily unavailable. Try again later.";
    expect(resolveChatError({ message: picture, code: "image_spend_cap", isPaid: true, t })).toEqual({
      kind: "generic",
      message: "chat.image_spend_cap",
    });
    expect(
      resolveChatError({ message: "Service temporarily unavailable.", code: "unavailable", isPaid: true, t }),
    ).toEqual({ kind: "generic", message: "common.service_unavailable" });
  });

  // The turn's own failure frames (modules/chat/transport/stream_events.py) named no code, and their
  // English showed: "Something went wrong. Try again.", "Chat not found.", "The server is
  // restarting. Send again in a moment.", "Failed to save the response. Please retry."
  it.each([
    ["failed", "Something went wrong. Try again.", "chat.error_generic"],
    ["failed", "Could not generate image", "chat.error_generic"],
    ["not_found", "Chat not found.", "chat.error_generic"],
    ["server_restarting", "The server is restarting. Send again in a moment.", "chat.server_restarting"],
    ["reply_not_saved", "Failed to save the response. Please retry.", "chat.reply_not_saved"],
  ])("words the turn's %s frame in the phone's language", (code, english, key) => {
    expect(resolveChatError({ message: english, code, isPaid: false, t })).toEqual({ kind: "generic", message: key });
  });

  describe("on a Hindi phone", () => {
    beforeAll(async () => { await ensureLocale("hi"); });
    afterAll(async () => { await ensureLocale("en"); });

    it.each([
      ["spend_cap", undefined, "Raylem is at capacity for today, so new messages are paused for everyone.", "chat.spend_cap"],
      ["spend_cap", "image_generation", "Image generation is temporarily unavailable. Try again later.", "chat.image_spend_cap"],
    ] as const)("says the %s frame (feature %s) in Hindi", (code, feature, english, key) => {
      const hindi = i18n.getFixedT("hi");
      const resolved = resolveChatError({ message: english, code: refusalCode(code, feature), isPaid: false, t: hindi });
      // The Hindi line, its reset time filled in on the phone's clock.
      expect(resolved.message).toBe(hindi(key));
      expect(resolved.message.startsWith(hi[key].split("{{")[0])).toBe(true);
      expect(resolved.message).not.toContain("{{");
      expect(resolved.message).not.toBe(english);
    });
  });

  // Audit 2026-12-04: a refusal coded with nothing of its own here showed the server's English
  // in every language ("Auth timeout", "Missing token", "Invalid JSON", "Not available").
  it.each([
    ["auth_timeout", "Auth timeout"],
    ["missing_token", "Missing token"],
    ["invalid", "Invalid regenerate request"],
    ["not_available", "Not available"],
    ["unauthorized", "Unauthorized"],
  ])("never shows the English of a coded refusal it has no words for: %s", (code, english) => {
    expect(resolveChatError({ message: english, code, isPaid: false, t })).toEqual({
      kind: "generic",
      message: "chat.error_generic",
    });
  });

  it("shows an uncoded message as it is: the phone's own, already translated", () => {
    expect(resolveChatError({ message: "Keine Verbindung.", isPaid: false, t })).toEqual({
      kind: "generic",
      message: "Keine Verbindung.",
    });
  });

  it("falls back for an empty message", () => {
    expect(resolveChatError({ message: "", isPaid: false, t })).toEqual({
      kind: "generic",
      message: "chat.error_generic",
    });
  });
});


// Review 2026-12-04: a day's spend cap was a generic error; Send stayed on and each send was
// refused again.
describe("spend caps", () => {
  const t = (key: string) => key;
  it.each([
    ["user_spend_cap", "chat.user_spend_cap", true],
    // Recall's own daily cap pauses Free, no limit of the user's: Send stays on.
    ["spend_cap", "chat.spend_cap", undefined],
  ])("%s is a notice with nothing to retry; the account's own cap turns Send off", (code, key, out) => {
    const resolved = resolveChatError({ message: "server words", code, isPaid: false, t });
    expect(resolved).toEqual(out ? { kind: "notice", message: key, outOfMessages: true } : { kind: "notice", message: key });
  });
});

// A picture made in a chat turn (Regenerate on a picture, a send read as a picture) that failed:
// the server names it a picture's, and the card says what the composer's pictures say.
it("words a chat turn's failed picture as the picture's, and any other failure as the reply's", () => {
  const t = (key: string) => key;
  const code = (feature?: string) => refusalCode("failed", feature);
  expect(resolveChatError({ message: "x", code: code("image_generation"), isPaid: false, t })).toEqual({
    kind: "generic", message: "chat.image_gen_failed",
  });
  expect(resolveChatError({ message: "x", code: code(), isPaid: false, t })).toEqual({
    kind: "generic", message: "chat.error_generic",
  });
});

// A refusal of POST /images/generate: what the card says, and whether its Retry could succeed.
describe("picture refusals", () => {
  const t = (key: string) => key;
  it.each([
    // The image service failed: asking again may work.
    ["upstream_failed", { message: "chat.image_gen_failed", retryable: true }],
    // Pictures switched off on the server, a request it cannot use: Retry failed the same way.
    ["not_available", { message: "chat.image_gen_failed", retryable: false }],
    ["invalid", { message: "chat.image_gen_failed", retryable: false }],
    ["content_blocked", { message: "chat.image_content_blocked", retryable: false }],
    ["spend_cap", { message: "chat.image_spend_cap", retryable: true }],
    // The account's own ceiling: the day is used up, as for a send.
    ["user_spend_cap", { message: "chat.user_spend_cap", retryable: false, outOfMessages: true }],
    ["daily_limit", { message: "chat.image_daily_limit_free", retryable: false }],
    // The chat's catch-all names a reply; a picture says its own line (a reference photo gone, a
    // failure with no words, a code the phone does not know).
    ["not_found", { message: "chat.image_gen_failed", retryable: true }],
    ["failed", { message: "chat.image_gen_failed", retryable: true }],
    ["something_new", { message: "chat.image_gen_failed", retryable: true }],
  ])("%s", (code, expected) => {
    expect(resolvePictureRefusal({ message: "server words", code, isPaid: false, t })).toEqual(expected);
  });
});
