import { fullEmailText } from "@/features/drafts/model/emailCompose";

it("builds full copy text", () => {
  const draft = { to: "wife@example.com", subject: "Thinking of You", body: "My love,\n\nJust thinking of you." };
  expect(fullEmailText(draft)).toBe("To: wife@example.com\nSubject: Thinking of You\n\nMy love,\n\nJust thinking of you.");
});
