/**
 * Regression guard: every pattern a streaming reply runs through grows linearly.
 *
 * The markdown, maths, code and emoji passes run again on each streamed chunk of a reply, so
 * a pattern that is quadratic on some text (a long run of spaces, digits, blank lines or `[`
 * that it scans again from each of its characters) stutters the chat while one long reply
 * streams. 2026-12-14 rewrote 106 such patterns to read each run once (`lib/textRuns.ts`,
 * `lib/markdown/bracketLinks.ts`, `linearTextReads.test.ts`).
 *
 * This reads every module those passes import, takes each pattern they hold (written as a
 * literal, or built when the module loads, `new RegExp(String.raw`…`)`), and times it on a
 * long run of one piece of text with an ending that fails it, at 3,000 and at 12,000
 * characters: four times the text takes a linear pattern about four times as long and a
 * quadratic one sixteen.
 *
 * Not screened: a pattern built inside a function as it runs, and a hand-written loop (a
 * reader retried from every opener); `linearTextReads.test.ts` times those passes whole.
 *
 * KNOWN_SLOW pins a pattern that may stay slow, with why its text stays short. It only
 * shrinks: an entry no longer in the modules fails, so delete it with the pattern.
 */

declare const __dirname: string;
/* eslint-disable @typescript-eslint/no-require-imports -- @types/node is not installed (see libLayout.test.ts) */
const { readFileSync, existsSync } = require("node:fs") as {
  readFileSync: (path: string, encoding: "utf8") => string;
  existsSync: (path: string) => boolean;
};
const ts = require("typescript") as typeof import("typescript");
/* eslint-enable @typescript-eslint/no-require-imports */

/** apps/mobile, spelled without `..` (a module's path is checked for `__tests__`). */
const ROOT = __dirname.slice(0, -"/lib/__tests__".length);

/** What runs on each streamed chunk, or on each settled reply: the passes and their readers. */
const ENTRIES = [
  "lib/markdown/preprocessStream.ts",
  "lib/markdown/preprocess.ts",
  "lib/markdown/assistantMessageContent.ts",
  "lib/codeTokenize.ts",
  "lib/math/latexPreprocess.ts",
  "features/chat/model/emojiPlacement.ts",
  "components/markdown/rules/textWithMathSegments.ts",
];
/** Read for their literals only: they import the app's components, which load nowhere here. */
const READ_ONLY = ["components/markdown/streamingEnd.tsx", "components/markdown/StreamingCursor.tsx"];

/** `file /source/flags` → why its text stays short. */
const KNOWN_SLOW: Record<string, string> = {
  // A lazy span read from every `\(` (or `\[`, `$$`) when none closes: about 35 ms at 16,000
  // characters on a Mac, under the scan that found the 106. A reader that stops at the first
  // opener with no closer after it (none later has one either) would make them linear.
  "lib/markdown/workoutSection.ts /\\$\\$[\\s\\S]*?\\$\\$|\\$[^$\\n]*\\$|\\\\\\([\\s\\S]*?\\\\\\)|\\\\\\[[\\s\\S]*?\\\\\\]/g":
    "a maths span with no closer: open, read it once (follow-up)",
  "lib/math/normalizeImplicit.ts /\\\\\\[[\\s\\S]+?\\\\\\]|\\\\\\([\\s\\S]+?\\\\\\)/g":
    "a display span with no closer: open, read it once (follow-up)",
};

/** The shapes that found them: one piece of text repeated, then an ending that fails it. */
const ATOMS = [
  " ", "a", "A", "1", "\n", "\t", "-", ".", ",", "'", "*", "$", "\\", "(", ")", "[", "é", "ሀ", "_",
  "/", ":", "=", "+", "x", "aa ", "a ", "1 ", "a1", "aA", "a-", "a.", " a", "\\(", "**", "$$",
  "1.", "1,", "`", "|", "#", "> ", "- ", "[a](", "](check",
];
const ENDINGS = ["", "!", "\u0000", "a", "1", " ", "\n"];
const SHORT = 3_000;
const LONG = 12_000;

type Pattern = { file: string; source: string; flags: string };

/** An app module an import names, or null for a package's. */
function resolveImport(from: string, spec: string): string | null {
  let base: string;
  if (spec.startsWith("@/")) base = `${ROOT}/${spec.slice(2)}`;
  else if (spec.startsWith(".")) base = `${from.slice(0, from.lastIndexOf("/"))}/${spec}`;
  else return null;
  for (const ext of [".ts", ".tsx", "/index.ts"]) if (existsSync(base + ext)) return base + ext;
  return null;
}

/** The entries and every app module they import, transitively (no tests, no vendored code). */
function streamingModules(): string[] {
  const seen = new Set<string>();
  const stack = [...ENTRIES, ...READ_ONLY].map((entry) => `${ROOT}/${entry}`);
  while (stack.length > 0) {
    const file = stack.pop()!;
    if (seen.has(file)) continue;
    seen.add(file);
    if (READ_ONLY.some((entry) => file.endsWith(entry))) continue;
    for (const imported of ts.preProcessFile(readFileSync(file, "utf8"), true, true).importedFiles) {
      const found = resolveImport(file, imported.fileName);
      if (found && !/vendor|generated|__tests__/.test(found)) stack.push(found);
    }
  }
  return [...seen];
}

const relative = (file: string) => file.slice(file.indexOf("/apps/mobile/") + "/apps/mobile/".length);

/** Every regex literal in `file`. */
function literalPatterns(file: string): Pattern[] {
  const source = ts.createSourceFile(file, readFileSync(file, "utf8"), ts.ScriptTarget.Latest, true);
  const found: Pattern[] = [];
  const visit = (node: import("typescript").Node) => {
    if (node.kind === ts.SyntaxKind.RegularExpressionLiteral) {
      const text = node.getText();
      const end = text.lastIndexOf("/");
      found.push({ file: relative(file), source: text.slice(1, end), flags: text.slice(end + 1) });
    }
    ts.forEachChild(node, visit);
  };
  visit(source);
  return found;
}

/** Every pattern the entries build as they load (`new RegExp(…)`, `RegExp(…)`), with its module. */
function builtPatterns(): Pattern[] {
  const found: Pattern[] = [];
  const Original = RegExp;
  const note = (args: unknown[]) => {
    // The constructor's caller: the first frame past this test's own. A package's pattern (Prism's
    // grammars, built as codeTokenize loads them) is the package's, not the app's.
    const caller = (new Error().stack ?? "").split("\n").slice(1).find((line) => !line.includes("__tests__"));
    const file = caller?.match(/\/apps\/mobile\/([^:)]+)/)?.[1];
    if (!file || file.startsWith("node_modules/")) return;
    try {
      const re = Reflect.construct(Original, args) as RegExp;
      found.push({ file, source: re.source, flags: re.flags });
    } catch {
      // An invalid pattern throws for its caller as it would have.
    }
  };
  globalThis.RegExp = new Proxy(Original, {
    construct(target, args) {
      note(args);
      return Reflect.construct(target, args);
    },
    apply(target, self, args) {
      note(args);
      return Reflect.apply(target, self, args);
    },
  });
  try {
    jest.isolateModules(() => {
      // eslint-disable-next-line @typescript-eslint/no-require-imports -- each entry loads in isolation, its module-level patterns built under the proxy
      for (const entry of ENTRIES) require(`${ROOT}/${entry}`);
    });
  } finally {
    globalThis.RegExp = Original;
  }
  return found;
}

/** Milliseconds `re` takes to find every match in `text`. */
function matchTime(re: RegExp, text: string): number {
  re.lastIndex = 0;
  const start = performance.now();
  let found = 0;
  for (let match = re.exec(text); match !== null && found < 100_000; match = re.exec(text), found += 1) {
    if (match[0] === "") re.lastIndex += 1;
  }
  return performance.now() - start;
}

/** The fastest of `runs` timings. */
const fastest = (re: RegExp, text: string, runs: number) =>
  Math.min(...Array.from({ length: runs }, () => matchTime(re, text)));

/** The shape on which `pattern` grows faster than its text, or null. */
function quadraticShape(pattern: Pattern): string | null {
  const flags = pattern.flags.includes("g") ? pattern.flags : `${pattern.flags}g`;
  const re = new RegExp(pattern.source, flags);
  for (const atom of ATOMS) {
    for (const ending of ENDINGS) {
      const short = atom.repeat(Math.floor(SHORT / atom.length)) + ending;
      if (matchTime(re, short) < 0.3) continue;
      const long = atom.repeat(Math.floor(LONG / atom.length)) + ending;
      // The fastest of several runs, so a pause for garbage collection is never read as growth.
      const grows = (runs: number) => {
        const longTime = fastest(re, long, runs);
        return longTime > 4 && longTime / Math.max(fastest(re, short, runs), 0.05) > 7;
      };
      if (grows(2) && grows(5)) return `${JSON.stringify(atom)} repeated, then ${JSON.stringify(ending)}`;
    }
  }
  return null;
}

const keyOf = (pattern: Pattern) => `${pattern.file} /${pattern.source}/${pattern.flags}`;

describe("the patterns a streaming reply runs through", () => {
  const modules = streamingModules();
  const patterns = new Map<string, Pattern>();
  for (const pattern of [...modules.flatMap(literalPatterns), ...builtPatterns()]) {
    let re: RegExp;
    try {
      re = new RegExp(pattern.source, pattern.flags);
    } catch {
      continue;
    }
    const unique = `${re.source}/${re.flags}`;
    if (!patterns.has(unique)) patterns.set(unique, { ...pattern, source: re.source, flags: re.flags });
  }

  it("are found: the passes' modules, their literals and the patterns they build", () => {
    expect(modules.length).toBeGreaterThan(150);
    expect(patterns.size).toBeGreaterThan(800);
    expect([...patterns.values()].some((pattern) => pattern.file === "lib/markdown/nameLines.ts")).toBe(true);
  });

  it("grow linearly with their text, but for the pinned ones", () => {
    const quadratic = [...patterns.values()]
      .filter((pattern) => !(keyOf(pattern) in KNOWN_SLOW))
      .flatMap((pattern) => {
        const shape = quadraticShape(pattern);
        return shape === null ? [] : [`${keyOf(pattern)} on ${shape}`];
      });
    expect(quadratic).toEqual([]);
  }, 60_000);

  it("pin only patterns still in the modules", () => {
    const keys = new Set([...patterns.values()].map(keyOf));
    expect(Object.keys(KNOWN_SLOW).filter((key) => !keys.has(key))).toEqual([]);
  });
});
