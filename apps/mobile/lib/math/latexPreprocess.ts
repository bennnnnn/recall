import { normalizeUnicodeScripts, normalizeUnicodeSubscripts } from "@/lib/unicodeSupSub";

import { repairLeakedMath } from "@/lib/math/healMathSource";
import { rewriteLatexChemistry } from "@/lib/math/latexChemistry";
import { CMD_REPLACEMENTS } from "@/lib/math/latexCommands";
import { rewriteLatexDialects } from "@/lib/math/latexDialects";
import { uprightNotation } from "@/lib/math/latexUpright";
import { braceFractionArguments, isParenthesizedArgument, readGroup } from "@/lib/math/latexGroups";
import { latexNameKind, symbolGlyph } from "@/lib/math/latexNames";
import { rewriteLatexStructure } from "@/lib/math/latexStructure";
import { rewriteSolutionSeparatorBars } from "@/lib/math/solutionBars";
import { trimTrailing } from "@/lib/textRuns";
import {
  NATIVE_LITERAL_APOSTROPHE_MARKER,
  NATIVE_LITERAL_LEFT_BRACE_MARKER,
  NATIVE_LITERAL_RIGHT_BRACE_MARKER,
  NATIVE_UPRIGHT_END_MARKER,
  NATIVE_UPRIGHT_START_MARKER,
  UPRIGHT_TEXT_COMMAND_RE,
  UPRIGHT_TEXT_UNWRAP_RE,
  restoreMathEscapes,
} from "@/lib/math/textMarkers";

// Bracket glyphs for the matrix family, by the letter before "matrix" or
// "smallmatrix" ("" draws no bracket at all), matching how KaTeX draws each.
const ENV_BRACKETS: Record<string, [string, string]> = {
  "": ["", ""],
  p: ["(", ")"],
  b: ["[", "]"],
  v: ["|", "|"],
  V: ["‖", "‖"],
  B: [NATIVE_LITERAL_LEFT_BRACE_MARKER, NATIVE_LITERAL_RIGHT_BRACE_MARKER],
};

const ENV_RE = /\\begin\{([A-Za-z]+)\*?\}([\s\S]*?)\\end\{\1\*?\}/g;
// Environments whose first argument is a column or alignment spec, not content.
const ENV_SPEC = new Set(["array", "subarray", "crampedsubarray", "alignat", "alignedat", "xalignat", "xxalignat"]);

/** Split a LaTeX environment body into rows ("\\" is the row separator) and
 * cells within a row ("&" is the column/alignment separator), trimming each. */
function splitEnvRows(body: string): string[][] {
  return body
    .split("\\\\")
    .map((row) => row.trim())
    .filter(Boolean)
    .map((row) => row.split("&").map((cell) => cell.trim()));
}

/**
 * Native MathText flattens environments into readable rows. Display math
 * does not take this path: MathBlock sends the original LaTeX to MathJax-SVG,
 * which scales the brackets. This fallback exists so a matrix still reads
 * as rows if MathJax cannot parse it.
 */
function expandLatexEnvironments(latex: string): string {
  return latex.replace(ENV_RE, (_match, env: string, body: string) => {
    // \begin{array}{cc}… — the column spec ({cc}, {c|c}, …) is the first
    // thing in the body and carries no plain-text meaning. Strip a leading
    // braced group before splitting rows, otherwise it leaks as "{cc}" in
    // the first cell.
    let envBody = body;
    if (ENV_SPEC.has(env) && envBody.trimStart().startsWith("{")) {
      const group = readGroup(envBody, envBody.indexOf("{"));
      if (group) envBody = envBody.slice(group.next);
    }
    const rows = splitEnvRows(expandLatexEnvironments(envBody));
    if (!rows.length) return "";
    if (/cases$/.test(env)) {
      // Piecewise: "expr & condition" per row → "expr if condition".
      return rows
        .map(([expr, cond]) => (cond ? `${expr} if ${cond}` : (expr ?? "")))
        .join("; ");
    }
    const matrix = /^([pbvVB]?)(?:small)?matrix$/.exec(env);
    if (!matrix) {
      // Alignment columns carry no visible meaning outside KaTeX's layout —
      // just join the cells with a space and each row with a separator.
      return rows.map((cells) => cells.join(" ")).join(";  ");
    }
    const [open, close] = ENV_BRACKETS[matrix[1]] ?? ["[", "]"];
    const matrixRows = rows.map((cells) => cells.join(", "));
    return `${open}${matrixRows.join("; ")}${close}`;
  });
}

/** Primes a glyph counts: a typed `'` or `′` one, `″` two, `‴` three. */
const PRIME_COUNT: Record<string, number> = { "'": 1, "′": 1, "″": 2, "‴": 3 };

/** Whether the primes from `i` to `end` are a postfix on the atom before them. A typed `'`
 * may be an apostrophe ("don't", a quoted 'word'), so it follows one letter, a command, a
 * digit or a closing bracket and no letter follows it; `′` `″` `‴` are only ever primes. */
function isPostfixPrime(source: string, i: number, end: number): boolean {
  const previous = source[i - 1] ?? "";
  if (source[i] !== "'") return /[0-9A-Za-z)\]}|α-ωΑ-Ω]/.test(previous);
  let atom = /[0-9)\]}α-ωΑ-Ω]/.test(previous);
  if (/[A-Za-z]/.test(previous)) {
    let wordStart = i - 1;
    while (wordStart > 0 && /[A-Za-z]/.test(source[wordStart - 1])) wordStart -= 1;
    atom = wordStart === i - 1 || source[wordStart - 1] === "\\";
  }
  return atom && !/[A-Za-z]/.test(source[end] ?? "");
}

/** Native postfix primes are math glyphs, not prose quotation marks.
 * Keep text-command contents and escaped quotes literal through recursive
 * fraction/root parsing. KaTeX receives only restoreMathEscapes, never this.
 * A prime is a superscript, as in TeX (`f'` is `f^{\prime}`), so it is emitted as one and
 * drawn raised at script size: on the baseline at full size, the math face's prime (cut to
 * be a superscript) read as a slash and f″ as "f//". Arcminutes (2′ 30″) are set the same. */
function normalizeNativeDerivativePrimes(source: string): string {
  let out = "";
  for (let i = 0; i < source.length;) {
    if (source[i] === "\\") {
      const textCommand = UPRIGHT_TEXT_COMMAND_RE.exec(source.slice(i));
      if (textCommand) {
        let groupAt = i + textCommand[0].length;
        while (source[groupAt] === " ") groupAt += 1;
        const group = source[groupAt] === "{" ? readGroup(source, groupAt) : null;
        if (group) {
          out += source.slice(i, group.next).replace(/'/g, NATIVE_LITERAL_APOSTROPHE_MARKER);
          i = group.next;
          continue;
        }
        if (source[groupAt] === "{") {
          // An incomplete text group stays literal; do not rescan nested
          // text openers or reinterpret its apostrophes as derivatives.
          out += source.slice(i).replace(/'/g, NATIVE_LITERAL_APOSTROPHE_MARKER);
          break;
        }
      }
      if (source[i + 1] && !/[A-Za-z]/.test(source[i + 1])) {
        out += source.slice(i, i + 2).replace(/'/g, NATIVE_LITERAL_APOSTROPHE_MARKER);
        i += 2;
        continue;
      }
    }
    if (PRIME_COUNT[source[i]]) {
      // A typed run and a Unicode run are read apart: `'` may be an apostrophe.
      const typed = source[i] === "'";
      let end = i;
      let count = 0;
      while (PRIME_COUNT[source[end]] && (source[end] === "'") === typed) {
        count += PRIME_COUNT[source[end]];
        end += 1;
      }
      if (isPostfixPrime(source, i, end)) {
        out += `^{${count === 1 ? "′" : count === 2 ? "″" : count === 3 ? "‴" : "′".repeat(count)}}`;
      } else {
        out += source.slice(i, end);
      }
      i = end;
      continue;
    }
    out += source[i];
    i += 1;
  }
  return out;
}

function upright(text: string): string {
  return text ? `${NATIVE_UPRIGHT_START_MARKER}${text}${NATIVE_UPRIGHT_END_MARKER}` : "";
}

/** An upright group as drawn: a script inside it (`\mathrm{SO_4^{2-}}`, `\mathrm{H_2O}`) is a
 * real script on the upright letters, as in TeX, never its `_4^{2-}` source. An underscore
 * escaped for text mode before a brace group (`\text{white\_{pigment}}`) is a script too:
 * those braces only ever hold one, and drawn as written they read "white_{pigment}". */
function uprightRuns(value: string): string {
  let out = "";
  let run = "";
  for (let i = 0; i < value.length;) {
    const escapedScript = value.startsWith("\\_{", i) ? readGroup(value, i + 2) : null;
    if (escapedScript) {
      out += upright(run) + "_" + value.slice(i + 2, escapedScript.next);
      run = "";
      i = escapedScript.next;
      continue;
    }
    if ((value[i] === "_" || value[i] === "^") && value[i - 1] !== "\\" && i + 1 < value.length) {
      const group = value[i + 1] === "{" ? readGroup(value, i + 1) : null;
      const end = group ? group.next : i + 2;
      out += upright(run) + value.slice(i, end);
      run = "";
      i = end;
      continue;
    }
    run += value[i];
    i += 1;
  }
  return out + upright(run);
}

/**
 * A text group's own commands as the characters they set: `\text{\textdegree}` is "°" and
 * `\text{50\%}` "50%". Drawn as written, a follow-up read "45^\textdegree".
 */
function textModeSymbols(value: string): string {
  return value
    .replace(/\\([A-Za-z]+)(?![A-Za-z]) ?/g, (command, name: string) =>
      latexNameKind(name) === "symbol" ? symbolGlyph(name) : command,
    )
    .replace(/\\([%$#])/g, "$1");
}

function preserveNativeUprightRuns(source: string): string {
  let out = "";
  for (let i = 0; i < source.length;) {
    if (source[i] === "\\") {
      const command = UPRIGHT_TEXT_COMMAND_RE.exec(source.slice(i));
      if (command) {
        let groupAt = i + command[0].length;
        while (source[groupAt] === " ") groupAt += 1;
        const group = source[groupAt] === "{" ? readGroup(source, groupAt) : null;
        if (group) {
          // TeX ignores a space before \text. The brace holds the visible
          // space (`43 \text{ per hour}`); keeping both shows `43  per`.
          if (/^\s/.test(group.value)) out = trimTrailing(out, (ch) => ch === " ");
          // Markdown attaches sentence punctuation to a math run as
          // `\text{.}` / `\text{,}`. Keep that punctuation in the adjacent
          // run so copy, wrapping, and tests see one continuous expression.
          out += /^[\s.,;:!?]+$/.test(group.value)
            ? group.value
            : uprightRuns(normalizeUnicodeSubscripts(textModeSymbols(group.value)));
          i = group.next;
          continue;
        }
      }
    }
    out += source[i];
    i += 1;
  }
  return out;
}

/** Where the brace group ending just before `end` opens, or -1. */
function groupStartBefore(source: string, end: number): number {
  let depth = 0;
  for (let i = end - 1; i >= 0; i -= 1) {
    if (source[i] === "}" && source[i - 1] !== "\\") depth += 1;
    else if (source[i] === "{" && source[i - 1] !== "\\") {
      depth -= 1;
      if (depth === 0) return i;
    }
  }
  return -1;
}

/** A function's name as a command: `\ln`, `\sin`, `\arg`, `\operatorname` (whose own
 * group is the name). `\frac` and `\sqrt` take their groups as arguments of another kind. */
function functionCommand(name: string): boolean {
  const kind = latexNameKind(name);
  return name === "operatorname" || kind === "function" || kind === "operator";
}

/**
 * Whether a brace group at `at` is a function's argument: it follows a function command
 * (`\ln{`, `\sin^{2}{`, `\operatorname{acot}{`) or a one-letter name (`f{`). SymPy braces
 * every function's argument; a command's was left whole and drew `ln((x² + 1 ))`.
 */
function followsFunctionHead(source: string, at: number): boolean {
  let end = at;
  if (source[end - 1] === "}") {
    const open = groupStartBefore(source, end);
    if (open < 0) return false;
    // A power on the name (`\sin^{2}`) or the name itself in braces (`\operatorname{acot}`).
    end = source[open - 1] === "^" || source[open - 1] === "_" ? open - 1 : open;
    if (end < open) {
      const name = /\\([A-Za-z]+)$/.exec(source.slice(0, end))?.[1];
      return name !== undefined && functionCommand(name);
    }
  }
  let start = end;
  while (start > 0 && /[A-Za-z]/.test(source[start - 1] ?? "")) start -= 1;
  if (start === end) return false;
  if (source[start - 1] === "\\") return functionCommand(source.slice(start, end));
  return end - start === 1;
}

/** TeX sets no space inside `\left( x \right)`. Drawn as written, SymPy's `x^{2} + 1 \right)`
 * read "x² + 1 )". Only beside a one-character bracket: `\left\langle x` keeps the space
 * that ends its name, and so does its `\right\rangle`. A run of spaces is read from its first. */
function tightSizedDelimiters(source: string): string {
  return source
    .replace(/(\\left\s*[([|])\s+/g, "$1")
    .replace(/(?<!\s)\s+(\\right\s*[)\]|])/g, "$1");
}

/** Unwrap only SymPy's invisible function-argument group, before escaped
 * set braces lose their backslashes. Ordinary brace groups stay unchanged. */
function unwrapSympyFunctionArguments(source: string): string {
  let out = "";
  for (let i = 0; i < source.length;) {
    if (source.startsWith("{\\left(", i) && followsFunctionHead(source, i)) {
      const group = readGroup(source, i);
      if (!group) { out += source.slice(i); break; }
      const body = group.value.trim();
      if (body.startsWith("\\left(") && body.endsWith("\\right)")) {
        const argument = `(${body.slice(6, -7).trim()})`;
        if (isParenthesizedArgument(argument)) {
          out += argument;
          i = group.next;
          continue;
        }
      }
      // A nonmatching complete group remains literal as a whole.
      out += source.slice(i, group.next);
      i = group.next;
      continue;
    }
    out += source[i];
    i += 1;
  }
  return out;
}

/** Unicode scripts become `^`/`_` scripts, except inside an upright run: that is drawn as
 * written, so `\mathrm{m/s²}` showed "m/s^2". There the ² glyph stays. */
function normalizeScriptsOutsideUpright(source: string): string {
  let out = "";
  let i = 0;
  while (i < source.length) {
    const start = source.indexOf(NATIVE_UPRIGHT_START_MARKER, i);
    const end = start < 0 ? -1 : source.indexOf(NATIVE_UPRIGHT_END_MARKER, start);
    if (end < 0) return out + normalizeUnicodeScripts(source.slice(i));
    out += normalizeUnicodeScripts(source.slice(i, start)) + source.slice(start, end + 1);
    i = end + 1;
  }
  return out;
}

/*
 * An upright run is final once it is marked. A part of `\frac`, `\sqrt`, a script or a brace
 * group is read again by its own nested parse, which preprocesses that slice of this output:
 * every step below then read the run's words as maths a second time. In
 * `\frac{\text{distance moved by effort}}{…}` "moved" became `\mathrm{moved}`, a run inside the
 * run whose start marker iOS draws as a 👕 emoji, and "by" `\text{ by }` set in maths italics
 * (phone, 2026-11-18). Each run is held as one private-use character until the steps are done.
 */
const HELD_RUN_FIRST = 0xe100;
const HELD_RUN_LAST = 0xefff;
const HELD_RUN_CHAR = /[-]/g;
const MARKED_RUN = new RegExp(
  `${NATIVE_UPRIGHT_START_MARKER}[^${NATIVE_UPRIGHT_START_MARKER}${NATIVE_UPRIGHT_END_MARKER}]*${NATIVE_UPRIGHT_END_MARKER}`,
  "g",
);

function holdUprightRuns(source: string): { text: string; runs: string[] } {
  const runs: string[] = [];
  // A source with a character of the held range already in it is read as before.
  if (!source.includes(NATIVE_UPRIGHT_START_MARKER) || /[-]/.test(source)) {
    return { text: source, runs };
  }
  const text = source.replace(MARKED_RUN, (run) => {
    if (HELD_RUN_FIRST + runs.length > HELD_RUN_LAST) return run;
    runs.push(run);
    return String.fromCharCode(HELD_RUN_FIRST + runs.length - 1);
  });
  return { text, runs };
}

function releaseUprightRuns(text: string, runs: readonly string[]): string {
  if (runs.length === 0) return text;
  return text.replace(HELD_RUN_CHAR, (held) => runs[held.charCodeAt(0) - HELD_RUN_FIRST] ?? held);
}

export function preprocessLatex(latex: string): string {
  const held = holdUprightRuns(latex);
  return releaseUprightRuns(preprocessUnmarkedLatex(held.text), held.runs);
}

function preprocessUnmarkedLatex(latex: string): string {
  // Package dialects (`\bm`, `\SI`, `\abs`) and mhchem become plain TeX first,
  // so their units and formulas reach the upright-run step below.
  // Units, sentence words and formulas a writer left in the maths font go upright
  // (lib/math/latexUpright.ts), the same rule MathJax's display path takes.
  const source = rewriteLatexChemistry(
    uprightNotation(rewriteLatexDialects(restoreMathEscapes(latex.trim()))),
  );
  let s = repairLeakedMath(
    normalizeNativeDerivativePrimes(unwrapSympyFunctionArguments(tightSizedDelimiters(source))),
  );
  s = preserveNativeUprightRuns(s);
  // Protect visible set delimiters before command replacement turns `\{`
  // into an ordinary `{`, which is otherwise indistinguishable from an
  // invisible TeX grouping brace. Sized set delimiters are visible too.
  s = s.replace(/\\left\\\{/g, NATIVE_LITERAL_LEFT_BRACE_MARKER);
  s = s.replace(/\\right\\\}/g, NATIVE_LITERAL_RIGHT_BRACE_MARKER);
  s = s.replace(
    /\\[Bb]ig(?:gl|gr|l|r|g)?\\\{/g,
    NATIVE_LITERAL_LEFT_BRACE_MARKER,
  );
  s = s.replace(
    /\\[Bb]ig(?:gl|gr|l|r|g)?\\\}/g,
    NATIVE_LITERAL_RIGHT_BRACE_MARKER,
  );
  // Two backslashes end a row: the brace after them opens the next one's group.
  s = s.replace(/\\([\\{}])/g, (escape, after: string) =>
    after === "{" ? NATIVE_LITERAL_LEFT_BRACE_MARKER : after === "}" ? NATIVE_LITERAL_RIGHT_BRACE_MARKER : escape);
  // Undo lib/markdown/preprocess.ts's PROTECTED_ESCAPE_MARKER substitution first,
  // before any command table below runs — see the marker's own doc comment.
  s = rewriteSolutionSeparatorBars(s);
  // OCR / models often emit Unicode supers/subs (`x²`, `a₁₀`) instead of
  // caret form. Rewrite to `^`/`_` so the segment parser builds real scripts.
  s = normalizeScriptsOutsideUpright(s);
  // Must run before every other substitution — it depends on the raw "\\"
  // row separator and "&" column separator, which later rules (e.g. the
  // \\, → " " spacing rule) would otherwise destroy.
  s = expandLatexEnvironments(s);
  // Boxes, colours, labels, spacing, sized delimiters, \binom and labelled
  // arrows keep only what is seen, with every argument brace-matched. A line
  // break or an alignment mark left outside an environment is only a gap.
  // Spaces before a mark are read from their first (`(?<!\s)`): tried from each, a long run of
  // them was quadratic.
  s = rewriteLatexStructure(s)
    .replace(/(?:(?<!\s)\s+)?\\\\\s*/g, "; ")
    .replace(/(?:(?<!\s)\s+)?(?<!\\)&\s*/g, " ");
  // \dfrac / \tfrac / \cfrac are display/text-style fractions — KaTeX treats
  // them like \frac, so normalize before parsing so parseFrac catches them
  // (otherwise they leak as raw "\dfrac{a}{b}" inline).
  s = s.replace(/\\[dct]frac/g, "\\frac");
  s = braceFractionArguments(s);
  for (const [re, rep] of CMD_REPLACEMENTS) {
    s = s.replace(re, rep);
  }
  // \sqrt{...} is handled by parseSqrt below (in the character-by-character
  // parser, not here) — a flat regex over `[^}]+` can't track nested braces,
  // so `\sqrt{\frac{M}{2}}` broke on the FIRST `}` (the one closing \frac's
  // own `{M}`), leaking the rest of the radicand as raw text. readGroup
  // already solves this correctly for \frac's num/den; \sqrt reuses it.
  // Nested `\textit` / `\mathrm` inside an upright run is already inside
  // markers. Unwrap the leftover command so the word is not shown raw.
  // One pass misses `\textit{\mathrm{a}}` because the inner `}` blocks the
  // outer match; each pass shrinks the string.
  for (let pass = 0; pass < 4; pass += 1) {
    UPRIGHT_TEXT_UNWRAP_RE.lastIndex = 0;
    const unwrapped = s.replace(UPRIGHT_TEXT_UNWRAP_RE, "$1");
    if (unwrapped === s) break;
    s = unwrapped;
  }
  // Accents stay as commands. parseAccent builds a segment whose rule is
  // measured from the child; combining marks are only the copy/speech form.
  return s.replace(/\\,/g, " ");
}

