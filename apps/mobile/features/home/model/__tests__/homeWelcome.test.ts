import i18n from "@/lib/i18n";
import { homeGreeting } from "@/features/home/model/homeWelcome";
import en from "@/lib/i18n/en.json";
import fr from "@/lib/i18n/fr.json";
import tr from "@/lib/i18n/tr.json";

describe("homeGreeting", () => {
  beforeAll(async () => {
    await i18n.init({
      lng: "en",
      resources: { en: { translation: en }, fr: { translation: fr }, tr: { translation: tr } },
    });
  });

  afterEach(async () => {
    await i18n.changeLanguage("en");
  });

  it("says hi by the first name, or hi there without one", () => {
    expect(homeGreeting("  bini  Lee ")).toBe("Hi, Bini");
    expect(homeGreeting("")).toBe("Hi there");
    expect(homeGreeting(null)).toBe("Hi there");
  });

  it("capitalises the name's first letter and keeps the rest as written", () => {
    expect(homeGreeting("mcKenzie")).toBe("Hi, McKenzie");
    expect(homeGreeting("élodie")).toBe("Hi, Élodie");
  });

  // Turkish writes a capital "i" as "İ": the phone's own locale said "Irem".
  it("capitalises in the app's language, whatever the phone's", async () => {
    await i18n.changeLanguage("tr");
    expect(homeGreeting("irem")).toContain("İrem");
    await i18n.changeLanguage("en");
    expect(homeGreeting("irem")).toBe("Hi, Irem");
  });

  it("speaks the phone's language, not the server's", async () => {
    await i18n.changeLanguage("fr");
    expect(homeGreeting("Sam")).toBe("Bonjour, Sam");
  });
});
