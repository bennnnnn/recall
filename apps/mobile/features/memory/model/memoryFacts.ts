export const MEMORY_TEXT_MAX_LENGTH = 4000;

/** The server owns the freshness stamp; editing changes the remembered text. */
export function stripMemoryAsOf(text: string): string {
  return text.trim().replace(/^As of \d{4}-\d{2}-\d{2}:\s*/i, "").trim();
}

/**
 * A lesson's progress line carries notes for the model after its first part
 * ('Learning X: reached Lesson 2, Limits (chat "…"). Covered: …'); the page shows that part.
 */
function withoutLessonBookkeeping(text: string): string {
  if (!/^Learning .+: reached Lesson \d+/.test(text)) return text;
  const cut = text.indexOf(' (chat "');
  return cut > 0 ? text.slice(0, cut) : text;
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
  return subject[1].charAt(0).toUpperCase() + subject[1].slice(1);
}
