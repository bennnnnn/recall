import { render } from "@testing-library/react-native";

import { EmailCard } from "@/features/drafts/components/EmailCard";

it("shows the draft to copy, with nothing to edit or send", async () => {
  const ui = await render(<EmailCard draft={{ to: "a@b.com", subject: "Friday", body: "I'll be there." }} />);
  expect(ui.getByText("I'll be there.")).toBeTruthy();
  expect(ui.getByText(/a@b\.com/)).toBeTruthy();
  expect(ui.getByText(/Friday/)).toBeTruthy();
  expect(ui.getAllByRole("button")).toHaveLength(1);
  expect(ui.getByLabelText("chat.email_card_copy")).toBeTruthy();
});
