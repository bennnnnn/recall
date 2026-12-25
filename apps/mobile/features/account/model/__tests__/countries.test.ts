import {
  countriesIn,
  savedCountryCode,
  savedCountryLabel,
  savedCountryName,
  searchCountries,
} from "@/features/account/model/countries";
import names from "@/features/account/model/countryNames.generated.json";
import { LANGUAGES } from "@/lib/i18n/languages";

const first = (query: string, language = "en") => searchCountries(query, language)[0]?.code;

it("names the same countries in every app language, each once", () => {
  expect(Object.keys(names).sort()).toEqual(LANGUAGES.map((language) => language.code).sort());
  const codes = countriesIn("en").map((country) => country.code).sort();
  expect(codes.length).toBeGreaterThan(190);
  expect(new Set(codes).size).toBe(codes.length);
  for (const { code } of LANGUAGES) {
    expect(countriesIn(code).map((country) => country.code).sort()).toEqual(codes);
  }
});

it("saves names the server takes, and reads each back as its own country", () => {
  for (const { code } of countriesIn("en")) {
    const saved = savedCountryName(code);
    expect(saved!.length).toBeLessThanOrEqual(64);
    expect(savedCountryCode(saved, "es")).toBe(code);
  }
});

it.each([
  ["eth", "en", "ET"],
  ["ኢት", "am", "ET"],
  ["ethiopia", "am", "ET"],
  ["cote d'iv", "en", "CI"],
  ["turkiye", "en", "TR"],
  ["turkey", "en", "TR"],
  ["usa", "en", "US"],
  ["uk", "en", "GB"],
  ["india", "en", "IN"],
  ["saint lucia", "en", "LC"],
  ["trinidad and", "en", "TT"],
])("finds %s in %s", (query, language, code) => {
  expect(first(query, language)).toBe(code);
});

it.each(["sain", "saint", "st", "st."])("finds every St. country, and only those, for %s", (query) => {
  expect(searchCountries(query, "en").map((country) => country.code)).toEqual(["BL", "SH", "KN", "LC", "MF", "PM", "VC"]);
});

it("finds nothing for nonsense, and everything for spaces", () => {
  expect(searchCountries("zzzz", "en")).toEqual([]);
  expect(searchCountries("  ", "en")).toHaveLength(countriesIn("en").length);
});

it("shows a saved country in the app's language, and typed text it does not know as it is", () => {
  expect(savedCountryLabel("Ethiopia", "am")).toBe("ኢትዮጵያ");
  expect(savedCountryLabel("usa", "en")).toBe("United States");
  expect(savedCountryLabel(" Narnia ", "en")).toBe("Narnia");
  expect(savedCountryLabel(null, "en")).toBe("");
  // Typed in the app's language it is read; in another it is not guessed at.
  expect(savedCountryLabel("Alemania", "es")).toBe("Alemania");
  expect(savedCountryCode("Alemania", "es")).toBe("DE");
  expect(savedCountryLabel("Congo", "en")).toBe("Congo");
  expect(savedCountryCode("Congo", "en")).toBeNull();
});

it("finds every country at each letter of its name, in every language", () => {
  const missed: string[] = [];
  for (const { code: language } of LANGUAGES) {
    for (const { code, name } of countriesIn(language)) {
      for (let end = 1; end <= name.length; end++) {
        const typed = name.slice(0, end);
        // As it is written, and with the dash and full stop a keyboard has.
        for (const query of new Set([typed, typed.replace(/\s*[–—]\s*/g, "-").replace(/॰/g, ".")])) {
          if (!searchCountries(query, language).some((found) => found.code === code)) missed.push(`${language}: ${query}`);
        }
      }
    }
  }
  expect(missed).toEqual([]);
});

it.each([["U.S.A.", "US"], ["U.S", "US"], ["u.k.", "GB"], ["U.A.E.", "AE"]])("reads %s as its letters", (typed, code) => {
  expect(first(typed)).toBe(code);
});
