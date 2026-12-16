/**
 * Usage counts read as numbers do in each language (Settings → Usage showed "957 of 1000").
 * Rendered through the real i18next with the app's own strings, not a stand-in `t`.
 */
import { createInstance } from "i18next";

import en from "@/lib/i18n/en.json";
import hi from "@/lib/i18n/hi.json";

async function renderer(lng: "en" | "hi") {
  const i18n = createInstance();
  await i18n.init({
    lng,
    resources: { en: { translation: en }, hi: { translation: hi } },
    interpolation: { escapeValue: false },
  });
  return i18n;
}

it("groups the counts the way each language does", async () => {
  const english = await renderer("en");
  expect(english.t("settings.usage_messages_left", { left: 957, total: 1000 })).toBe(
    "957 of 1,000 messages left today",
  );
  expect(english.t("chat.quota_nudge_messages", { count: 3 })).toBe("3 messages left");
  expect(english.t("chat.quota_nudge_messages", { count: 1 })).toBe("1 message left");
  expect(english.t("chat.quota_nudge_messages", { count: 1200 })).toBe("1,200 messages left");

  // Hindi groups by lakhs: 1,00,000, not 100,000.
  const hindi = await renderer("hi");
  expect(hindi.t("settings.usage_messages_left", { left: 1000, total: 100000 })).toContain("1,00,000");
});
