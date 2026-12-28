import { emailDraftPlace } from "@/features/drafts/model/emailCompose";

const REPLY =
  "**Yes:**\n```email\nSubject: Friday\n\nI'll be there.\n```\n" +
  "**No:**\n```email\nTo: a@b.com\nSubject: Friday\nI can't make it.\n```\n```message\nHi\n```\n";

it.each([
  ["Subject: Friday\n\nI'll be there.", 0],
  // Written with no blank line, and with spaces the card trims.
  ["To: a@b.com\nSubject: Friday\n\nI can't make it.", 1],
  ["To: a@b.com\nSubject: Friday\n\nI can't make it. \n", 1],
  ["Hi", -1],
  ["Subject: Friday\n\nMaybe.", -1],
])("%j is draft %i of the reply", (text, place) => {
  expect(emailDraftPlace(REPLY, text)).toBe(place);
});
