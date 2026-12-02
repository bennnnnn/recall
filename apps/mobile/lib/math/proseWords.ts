/**
 * The phone's one reading of "is this prose": runs of three or more Latin letters. Each caller
 * keeps its own threshold (two words for a formula's words, eight for a pasted word problem)
 * and says what it cuts out first, so a TeX command name ("frac", "neq") or a script label
 * (`W_{out}`) is not read as a word.
 */

const PROSE_WORD_RE = /[A-Za-z]{3,}/g;

/** Two such words in a row, each a whole word: "the answer", never "x = 2 + y". */
const TWO_WORDS_IN_A_ROW_RE = /\b[a-zA-Z]{3,}\b\s+\b[a-zA-Z]{3,}\b/;

type ProseWordOptions = {
  /** Cut out first, each match replaced by a space, in this order. */
  drop?: readonly RegExp[];
  /** A word this matches is maths ("sin", "max"), not prose, and is not counted. */
  mathWords?: RegExp;
};

/** How many words of three letters or more `text` holds, after `drop`, less `mathWords`. */
export function proseWordCount(text: string, options: ProseWordOptions = {}): number {
  let rest = text;
  for (const pattern of options.drop ?? []) rest = rest.replace(pattern, " ");
  const words = rest.match(PROSE_WORD_RE) ?? [];
  const { mathWords } = options;
  return mathWords ? words.filter((word) => !mathWords.test(word)).length : words.length;
}

/** Two whole words of three letters or more, one right after the other. */
export function hasTwoWordsInARow(text: string): boolean {
  return TWO_WORDS_IN_A_ROW_RE.test(text);
}
