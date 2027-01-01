/**
 * A worked layout's own words in each app language. The API writes them in the language of
 * the reply ("Un coche acelera de 0 a 25 m/s en 5 s…" is worked under **Datos**, not
 * **Given**; `modules/chat/worked/worked_language.py`), and the phone lays a worked reply out by its
 * headings in any of them. `docs/fixtures/worked_words.json` holds this table and the
 * API's to one (`workedWords.test.ts`).
 */
export const WORKED_WORDS = {
  en: { given: "Given", required: "Required", solution: "Solution", substitution: "Substitution", steps: "Steps", answer: "Answer", check: "Check", where: "where", solve_for: "Solve for {symbol}" },
  es: { given: "Datos", required: "Incógnita", solution: "Solución", substitution: "Sustitución", steps: "Pasos", answer: "Respuesta", check: "Comprobación", where: "donde", solve_for: "Despejamos {symbol}" },
  fr: { given: "Données", required: "Inconnue", solution: "Solution", substitution: "Application numérique", steps: "Étapes", answer: "Réponse", check: "Vérification", where: "où", solve_for: "On isole {symbol}" },
  pt: { given: "Dados", required: "Incógnita", solution: "Solução", substitution: "Substituição", steps: "Passos", answer: "Resposta", check: "Verificação", where: "onde", solve_for: "Isolamos {symbol}" },
  ru: { given: "Дано", required: "Найти", solution: "Решение", substitution: "Подстановка", steps: "Шаги", answer: "Ответ", check: "Проверка", where: "где", solve_for: "Выразим {symbol}" },
  tr: { given: "Verilenler", required: "İstenen", solution: "Çözüm", substitution: "Yerine koyma", steps: "Adımlar", answer: "Yanıt", check: "Sağlama", where: "burada", solve_for: "{symbol} yalnız bırakılır" },
  am: { given: "የተሰጠ", required: "የሚፈለገው", solution: "መፍትሄ", substitution: "እሴቶቹን መተካት", steps: "ደረጃዎች", answer: "መልስ", check: "ማረጋገጫ", where: "እዚህ", solve_for: "{symbol}ን ለብቻው ማውጣት" },
  hi: { given: "दिया गया", required: "ज्ञात करना है", solution: "हल", substitution: "मान रखने पर", steps: "चरण", answer: "उत्तर", check: "जाँच", where: "जहाँ", solve_for: "{symbol} को अलग करते हैं" },
} as const;

type HeadingKind = "given" | "required" | "solution" | "substitution" | "steps" | "answer";

/** One heading's word in every language, each once ("Solution" is French too). */
export function workedHeadings(kind: HeadingKind): readonly string[] {
  return [...new Set(Object.values(WORKED_WORDS).map((words) => words[kind]))];
}

/**
 * The Answer heading in every language, as a regex alternation: the readers that fold it
 * into the card below it (`attachAnswerHeading.ts`) or hold a stream's part open for that
 * card (`streamSegments.ts`) read **Respuesta** as they read **Answer**.
 */
export const ANSWER_WORDS_SOURCE = workedHeadings("answer").join("|");
