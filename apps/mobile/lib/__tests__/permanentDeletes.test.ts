/**
 * Every confirm before something is deleted for good says so, in every language: "This can't
 * be undone." Review of #3145: the to-do, memory and shared-link deletes lost or never had
 * the line while chats, files and the account kept it; the Library's, the drawer's bulk and
 * the all-chats deletes were held by nothing.
 */

import am from "@/lib/i18n/am.json";
import en from "@/lib/i18n/en.json";
import es from "@/lib/i18n/es.json";
import fr from "@/lib/i18n/fr.json";
import hi from "@/lib/i18n/hi.json";
import pt from "@/lib/i18n/pt.json";
import ru from "@/lib/i18n/ru.json";
import tr from "@/lib/i18n/tr.json";

/** Each language's one way of saying it, as its chat delete says it. */
const CANT_UNDO = {
  en: [en, "This can't be undone."],
  es: [es, "No se puede deshacer."],
  fr: [fr, "Action irréversible."],
  pt: [pt, "Não dá para desfazer."],
  ru: [ru, "Это нельзя отменить."],
  tr: [tr, "Bu geri alınamaz."],
  hi: [hi, "इसे वापस नहीं किया जा सकता।"],
  am: [am, "ይህ ሊቀለበስ አይችልም።"],
} as const;

/**
 * The body of every confirm whose delete has no undo and no way back, as the code asks for it
 * (a plural's base, whose every form in a language is held: `formsOf`).
 */
const PERMANENT = [
  "chat.delete_confirm_body",
  "delete.message",
  "drawer.bulk_delete_confirm_body",
  "gallery.delete_confirm_body",
  "memory.clear_page_body",
  "settings.delete_all_chats_body",
  "settings.memory_clear_all_confirm_body",
  "settings.shared_link_delete_body",
  "settings.shared_links_delete_all_body",
  "todos.clear_done_body",
  "todos.delete_confirm_body",
  "todos.delete_selected_body",
];

declare const __dirname: string;
// eslint-disable-next-line @typescript-eslint/no-require-imports -- @types/node is not installed, so node:fs is required untyped
const { readdirSync, readFileSync, statSync } = require("node:fs") as {
  readdirSync: (path: string) => string[];
  readFileSync: (path: string, encoding: "utf8") => string;
  statSync: (path: string) => { isDirectory: () => boolean };
};

const ROOT = `${__dirname}/../..`;
const SOURCE_DIRS = ["app", "features", "components", "lib", "contexts", "hooks", "ui"];

function sources(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = `${dir}/${name}`;
    if (statSync(path).isDirectory()) return name === "__tests__" || name === "i18n" ? [] : sources(path);
    return /\.tsx?$/.test(name) ? [path] : [];
  });
}

/** The key itself, or each plural form a language has of it (ru's `_few`, es's `_many`). */
function formsOf(bundle: Record<string, string>, key: string): string[] {
  if (key in bundle) return [key];
  return Object.keys(bundle).filter((name) => /^(.*)_(zero|one|two|few|many|other)$/.exec(name)?.[1] === key);
}

describe.each(Object.entries(CANT_UNDO))("%s", (_locale, [bundle, line]) => {
  it.each(PERMANENT)("%s says it can't be undone", (key) => {
    const strings = bundle as Record<string, string>;
    const forms = formsOf(strings, key);
    expect(forms.length).toBeGreaterThan(0);
    for (const form of forms) expect([form, strings[form]]).toEqual([form, expect.stringContaining(line)]);
  });
});

it("shows every one of those confirms somewhere in the app", () => {
  const code = SOURCE_DIRS.flatMap((dir) => sources(`${ROOT}/${dir}`))
    .map((path) => readFileSync(path, "utf8"))
    .join("\n");
  expect(PERMANENT.filter((key) => !code.includes(`"${key}"`))).toEqual([]);
});
