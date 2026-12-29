export const MEMORY_TEXT_MAX_LENGTH = 4000;

/** The server owns the freshness stamp; editing changes the remembered text. */
export function stripMemoryAsOf(text: string): string {
  return text.trim().replace(/^As of \d{4}-\d{2}-\d{2}:\s*/i, "").trim();
}

/**
 * A lesson's progress line carries notes for the model after its first part
 * ('Learning X: reached Lesson 2, Limits (chat "…"). Covered: …', the chat's name only when it
 * has one); the page shows that part, cut at whichever note comes first.
 */
function withoutLessonBookkeeping(text: string): string {
  if (!/^Learning .+: reached Lesson \d+/.test(text)) return text;
  const cuts = [text.indexOf(' (chat "'), text.indexOf(". Covered: ")].filter((at) => at > 0);
  return cuts.length ? text.slice(0, Math.min(...cuts)) : text;
}

/**
 * A fact as the user reads it: the saved line is written about "User" for the model
 * ("User prefers brief replies"); the page shows it as a note ("Prefers brief replies").
 */
export function factDisplayText(text: string): string {
  const plain = withoutLessonBookkeeping(stripMemoryAsOf(text));
  const possessive = /^(?:the )?user['’]s\s+(.+)$/i.exec(plain);
  if (possessive) return `Your ${possessive[1]}`;
  const subject = /^(?:the )?user\s+(.+)$/i.exec(plain);
  if (!subject) return plain;
  // "User and Sam are dating": the user is one of two subjects, so "You", not a bare "And".
  if (/^(?:and|or|with|&)\s/i.test(subject[1])) return `You ${subject[1]}`;
  return subject[1].charAt(0).toUpperCase() + subject[1].slice(1);
}

/**
 * An edited fact as it is saved: typed in the page's words (`factDisplayText`), kept in the
 * server's, which reads every fact as written about "User". The subject goes back on while the
 * line still opens on the word it hid it from; a line begun afresh is kept as typed.
 */
export function savedFactText(typed: string, saved: string): string {
  const text = typed.trim();
  const before = stripMemoryAsOf(saved);
  if (text === factDisplayText(saved)) return before;
  const line = withoutLessonBookkeeping(before);
  if (line !== before) {
    return /^Learning .+: reached Lesson \d+/.test(text) ? text + before.slice(line.length) : text;
  }
  const subject = /^(?:the )?user(?:['’]s)?\s+(\S+)/i.exec(before);
  const opens = /^\S+/.exec(text)?.[0] ?? "";
  const shownFirst = /^\S+/.exec(factDisplayText(saved))?.[0];
  if (!subject || opens.toLowerCase() !== shownFirst?.toLowerCase()) return text;
  const rest = text.slice(opens.length);
  if (shownFirst === "Your") return `User's${rest}`;
  return shownFirst === "You" ? `User${rest}` : `User ${subject[1]}${rest}`;
}
