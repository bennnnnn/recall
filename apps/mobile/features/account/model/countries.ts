/**
 * The countries a profile can name, in the app's languages. The account keeps the English name
 * (the server's prompt reads it, whatever language the app is in); the phone shows its own.
 */
import names from "./countryNames.generated.json";

type Country = { code: string; name: string };
type Row = string[];

const NAMES: Record<string, Row[]> = names;

/** Other names people type, by code. */
const ALSO: Record<string, string[]> = {
  AE: ["UAE", "Emirates"],
  CD: ["DR Congo", "DRC"],
  CI: ["Ivory Coast"],
  CZ: ["Czech Republic"],
  GB: ["UK", "Great Britain", "England", "Scotland", "Wales"],
  MO: ["Macau"],
  NL: ["Holland"],
  SZ: ["Swaziland"],
  TL: ["East Timor"],
  TR: ["Turkey"],
  US: ["US", "USA", "America"],
};

/** One form for comparing: no case, accents or punctuation ("Côte d’Ivoire" is "cote d ivoire"). */
function fold(text: string): string {
  return text
    .normalize("NFKD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .replace(/ı/g, "i")
    .replace(/&/g, " and ")
    // "U.S.A." is "usa".
    .replace(/\b([a-z])\.(?=[a-z]\b)/g, "$1")
    // Any dash is the typed one: Russian names Papua New Guinea with "—". "॰" is Hindi's full stop.
    .replace(/[.,'’()॰\p{Pd}\s]+/gu, " ")
    .trim()
    // Spelled out, so "sain" on the way to "saint" finds "St. Lucia" too. Only as the first
    // word: "united st" is on its way to "states".
    .replace(/^st\b/, "saint");
}

function rowsIn(language: string): Row[] {
  return NAMES[language] ?? NAMES.en;
}

function nameIn(language: string, code: string): string | null {
  return rowsIn(language).find((row) => row[0] === code)?.[1] ?? null;
}

/** Every country, named and sorted for `language`. */
export function countriesIn(language: string): Country[] {
  return rowsIn(language).map(([code, name]) => ({ code, name }));
}

/** The country with this code, or null for a code that is none of ours. */
export function countryByCode(code: string | null, language: string): Country | null {
  const name = code ? nameIn(language, code) : null;
  return code && name ? { code, name } : null;
}

/** What the account saves for a country. */
export function savedCountryName(code: string): string | null {
  return nameIn("en", code);
}

/**
 * The code of a saved country: ours, or text typed before there was a list ("usa"), in English or
 * the app's language. No other: "Congo" is one country in Spanish and either of two in English.
 */
export function savedCountryCode(saved: string | null | undefined, language: string): string | null {
  const wanted = fold(saved ?? "");
  if (!wanted) return null;
  const also = Object.keys(ALSO).find((code) => ALSO[code].some((name) => fold(name) === wanted));
  if (also) return also;
  for (const rows of [NAMES.en, rowsIn(language)]) {
    const row = rows.find(([, name]) => fold(name) === wanted);
    if (row) return row[0];
  }
  return null;
}

/** A saved country in the app's language; typed text that names none is shown as it is. */
export function savedCountryLabel(saved: string | null | undefined, language: string): string {
  return countryByCode(savedCountryCode(saved, language), language)?.name ?? saved?.trim() ?? "";
}

/**
 * The countries `query` finds, by their name in this language, in English or another common
 * name: the one it names ("uk" is not Ukraine), then those starting with it, then the rest.
 */
export function searchCountries(query: string, language: string): Country[] {
  const all = countriesIn(language);
  const wanted = fold(query);
  if (!wanted) return all;
  const exact: Country[] = [];
  const starts: Country[] = [];
  const holds: Country[] = [];
  for (const country of all) {
    const known = [country.name, savedCountryName(country.code) ?? "", ...(ALSO[country.code] ?? [])].map(fold);
    if (known.includes(wanted)) exact.push(country);
    else if (known.some((name) => name.startsWith(wanted))) starts.push(country);
    else if (known.some((name) => name.includes(wanted))) holds.push(country);
  }
  return [...exact, ...starts, ...holds];
}
