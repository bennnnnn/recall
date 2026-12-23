import {
  chatNeedsGeneratedTitle,
  displayChatTitle,
  provisionalAttachmentTitle,
  provisionalChatTitleForTest,
  sanitizeManualChatTitle,
} from "@/features/chat/model/title";
import factorials from "../../../../../../docs/fixtures/title_factorial_cases.json";

const t = (key: string) =>
  ({
    "common.untitled": "Untitled",
    "chat.title_generating": "Generating title…",
    "chat.title_image": "Image",
    "chat.title_file": "File",
  })[key] ?? key;

describe("chatTitle", () => {
  it.each(["Simplify (n + 1)!", "Python x**2", "n!", "7!!"])(
    "preserves mathematical operators in the drawer and rename field: %s", (title) => {
      expect(displayChatTitle(title, {}, t)).toBe(title);
      expect(sanitizeManualChatTitle(title)).toBe(title);
    },
  );

  // The server's unwrap reads the same fixture (test_title_quality.py): a title it kept
  // reads the same here and survives an unchanged rename.
  it.each(factorials.cases.map((c) => [c.title, "stored" in c ? c.stored : c.kept] as const))(
    "keeps a factorial's ! and a rename's own, as the server does: %s", (title, stored) => {
      expect(displayChatTitle(title, {}, t)).toBe(stored);
      expect(sanitizeManualChatTitle(title)).toBe(stored);
    },
  );

  it.each(factorials.cases.map((c) => [c.title, c.kept] as const))(
    "reads a line's ! as the server reads a generated title's: %s", (title, kept) => {
      expect(provisionalChatTitleForTest(title, t)).toBe(kept);
    },
  );

  it("displayChatTitle prefers stored title", () => {
    expect(displayChatTitle("Python tips", {}, t)).toBe("Python tips");
  });

  it("displayChatTitle shows generating placeholder", () => {
    expect(displayChatTitle(null, { generating: true }, t)).toBe("Generating title…");
  });

  it("displayChatTitle falls back to untitled", () => {
    expect(displayChatTitle(null, {}, t)).toBe("Untitled");
  });

  it("chatNeedsGeneratedTitle treats placeholders as missing", () => {
    expect(chatNeedsGeneratedTitle(null)).toBe(true);
    expect(chatNeedsGeneratedTitle("Untitled")).toBe(true);
    expect(chatNeedsGeneratedTitle("Homework")).toBe(false);
  });

  it("provisionalChatTitleForTest uses the first line and truncates", () => {
    expect(provisionalChatTitleForTest("What's still open for me to finish tonight?", t)).toBe(
      "What's still open for me to finish tonight",
    );
    expect(provisionalChatTitleForTest("  Hello\nsecond line", t)).toBe("Hello");
    expect(provisionalChatTitleForTest("   ", t)).toBeNull();
    expect(provisionalChatTitleForTest("x".repeat(60), t)).toBe(`${"x".repeat(47)}…`);
    expect(
      provisionalChatTitleForTest(
        "[Image: /attachments/aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee/file]",
        t,
      ),
    ).toBe("Image");
    expect(provisionalChatTitleForTest("[File: notes.pdf]", t)).toBe("File");
    expect(provisionalChatTitleForTest("What's in this image?\n\n[Image: local]", t)).toBe(
      "Image",
    );
  });

  it("provisionalAttachmentTitle is Image/File only", () => {
    expect(provisionalAttachmentTitle("hi", t)).toBeNull();
    expect(provisionalAttachmentTitle("good morning", t)).toBeNull();
    expect(
      provisionalAttachmentTitle(
        "[Image: /attachments/aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee/file]",
        t,
      ),
    ).toBe("Image");
    expect(provisionalAttachmentTitle("[File: notes.pdf]", t)).toBe("File");
  });

  // A photo-only first turn was titled "Image" in every language.
  it("titles an attachment-only first turn in the app's language", () => {
    const de = (key: string) => ({ "chat.title_image": "Bild", "chat.title_file": "Datei" })[key] ?? key;
    expect(provisionalAttachmentTitle("[Image: local]", de)).toBe("Bild");
    expect(provisionalAttachmentTitle("[File: notes.pdf]", de)).toBe("Datei");
  });

  // A rename to `Meeting with "Bob"` was saved as `Meeting with "Bob`.
  it.each([
    ['Meeting with "Bob"', 'Meeting with "Bob"'],
    ["Meeting with \u201cBob\u201d", "Meeting with \u201cBob\u201d"],
    ['"Bob" and "Alice"', '"Bob" and "Alice"'],
    ['"Say "hi""', 'Say "hi"'],
    ["'Bob's plan'", "Bob's plan"],
    ["Rock 'n' roll", "Rock 'n' roll"],
    ['"Trip plan', "Trip plan"],
    ['Trip plan"', "Trip plan"],
    ['"Meeting with "Bob"', 'Meeting with "Bob"'],
    // Every language's quotes pair: German closes with the mark English opens with.
    ["Treffen mit \u201eBob\u201c", "Treffen mit \u201eBob\u201c"],
    ["\u201eBob\u201c", "Bob"],
    ["R\u00e9union avec \u00abBob\u00bb", "R\u00e9union avec \u00abBob\u00bb"],
    ["\u00ab Plan \u00bb", "Plan"],
    ["Plan \u201aB\u2018", "Plan \u201aB\u2018"],
    ["\u2018Bob\u2019s plan\u2019", "Bob\u2019s plan"],
    // A quote with no space before it still opens one.
    ['Re:"Budget"', 'Re:"Budget"'],
    ['""Double""', "Double"],
    ['"Hello"', "Hello"],
    ["\u201cPlan\u201d", "Plan"],
    ["'Twas the night", "Twas the night"],
  ])("keeps quotes inside a title, strips only wrapping or stray ones: %s", (raw, kept) => {
    expect(sanitizeManualChatTitle(raw)).toBe(kept);
  });

  it("sanitizeManualChatTitle strips quotes and enforces length", () => {
    expect(sanitizeManualChatTitle('  "My chat"  ')).toBe("My chat");
    expect(sanitizeManualChatTitle('"My Trip Plan".')).toBe("My Trip Plan");
    expect(sanitizeManualChatTitle("New chat")).toBe("New chat");
    expect(sanitizeManualChatTitle("   ")).toBeNull();
    expect(sanitizeManualChatTitle("x".repeat(81))).toBeNull();
  });

  it("displayChatTitle unwraps dirty stored titles", () => {
    expect(displayChatTitle('"My Trip Plan".', {}, t)).toBe("My Trip Plan");
  });
});
