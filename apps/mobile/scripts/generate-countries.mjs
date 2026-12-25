#!/usr/bin/env node
/**
 * Builds features/account/model/countryNames.generated.json: every country's name in each app
 * language, from the Unicode CLDR data in Node, sorted as that language sorts them.
 *
 *   node scripts/generate-countries.mjs
 *
 * The phone cannot name them itself: Hermes has no Intl.DisplayNames.
 */
import { readdirSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const root = join(dirname(fileURLToPath(import.meta.url)), "..");
const languages = readdirSync(join(root, "lib", "i18n"))
  .filter((file) => file.endsWith(".json"))
  .map((file) => file.slice(0, -5))
  .sort();

/** Assigned codes nobody lives under, and codes for groups, retired or test regions. */
const NOT_A_HOME = new Set(
  "AC AQ BV CP CQ DG EA EU EZ GS HM IC QO TA TF UM UN XA XB ZZ AN BU CS DD DY FX HV NH NT RH SU TP VD YD YU ZR UK".split(" "),
);
/** CLDR's long names for these add a political note; its short ones are what people look for. */
const SHORT = new Set(["HK", "MO", "PS"]);

const letters = [..."ABCDEFGHIJKLMNOPQRSTUVWXYZ"];
const english = new Intl.DisplayNames(["en"], { type: "region", fallback: "none" });
const codes = letters
  .flatMap((a) => letters.map((b) => a + b))
  .filter((code) => !NOT_A_HOME.has(code) && english.of(code));

const lines = languages.map((language) => {
  const long = new Intl.DisplayNames([language], { type: "region", fallback: "none" });
  const short = new Intl.DisplayNames([language], { type: "region", style: "short", fallback: "none" });
  const rows = codes.map((code) => {
    const name = (SHORT.has(code) ? short : long).of(code);
    if (!name) throw new Error(`${language} has no name for ${code}`);
    return [code, name];
  });
  rows.sort((a, b) => a[1].localeCompare(b[1], language));
  return `  ${JSON.stringify(language)}: ${JSON.stringify(rows)}`;
});
writeFileSync(
  join(root, "features", "account", "model", "countryNames.generated.json"),
  `{\n${lines.join(",\n")}\n}\n`,
);
console.log(`Wrote ${codes.length} countries in ${languages.length} languages.`);
