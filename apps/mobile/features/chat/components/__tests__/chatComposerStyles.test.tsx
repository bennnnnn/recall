import { makeChatComposerStyles } from "@/features/chat/components/chatComposerStyles";
import { darkTheme, lightTheme } from "@/lib/theme/colors";
import { Space } from "@/lib/theme/space";

it.each([["light", lightTheme], ["dark", darkTheme]] as const)(
  "draws the %s composer flat: an edge in the page's color and no shadow (owner, 2026-12-24)",
  (_name, theme) => {
    const card = makeChatComposerStyles(theme).inputWrap;
    expect(card.borderColor).toBe(theme.bg);
    expect(card).not.toHaveProperty("shadowOpacity");
    expect(card).not.toHaveProperty("elevation");
    // The edge comes out of the padding: the row stays where COMPOSER_HEIGHT counts it.
    expect(Number(card.borderWidth) + Number(card.paddingVertical)).toBe(Space.xxs);
  },
);
