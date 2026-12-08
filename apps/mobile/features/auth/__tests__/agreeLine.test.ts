import am from "@/lib/i18n/am.json";
import en from "@/lib/i18n/en.json";
import es from "@/lib/i18n/es.json";
import fr from "@/lib/i18n/fr.json";
import hi from "@/lib/i18n/hi.json";
import pt from "@/lib/i18n/pt.json";
import ru from "@/lib/i18n/ru.json";
import tr from "@/lib/i18n/tr.json";

const LOCALES = { en, es, fr, pt, ru, tr, am, hi } as const;

// The sign-in tap is the account's AI-data consent (features/auth/api.ts), so the line under
// the buttons says what it agrees to: the Terms and Privacy Policy, and that outside AI
// services answer the user's chats, named (App Store 5.1.2(i)). The owner kept the shorter
// Terms-only line on 2026-11-06, approved the long line on 2026-11-27, and chose this short one
// on 2026-12-07 ("i have never seen other apps having all that").
// The clause comes before the links: each piece is its own block in a wrapping row, so a
// clause after them would start a line with its comma (review of #2939).
it("says continuing agrees to the outside AI services and to the Terms and Privacy Policy", () => {
  expect(en["login.agree_line"]).toBe(
    "By continuing, you agree that AI services like OpenAI and Anthropic answer your chats, " +
      "and to the <terms>Terms</terms> and <privacy>Privacy Policy</privacy>.",
  );
});

it.each(Object.entries(LOCALES))(
  "%s names the services and links the Terms and Privacy Policy",
  (_code, strings) => {
    const line = strings["login.agree_line"];
    for (const name of ["OpenAI", "Anthropic"]) expect(line).toContain(name);
    expect(line).toMatch(/<terms>[^<]+<\/terms>/);
    expect(line).toMatch(/<privacy>[^<]+<\/privacy>/);
  },
);
