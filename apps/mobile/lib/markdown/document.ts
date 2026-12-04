/**
 * A reply as an exported document (the PDF), and each card the reader cannot open outside
 * Recall (a chart, a graph, a molecule, a calculator) as a one-line label, with what the
 * picture shows when it says (a scene's `alt`). Control blocks (reminder and settings cards,
 * sources) are left out. The markdown stays for the printer to draw (maths as maths, code
 * as code).
 */

import { splitAnswerNotation } from "@/lib/answerNotation";
import {
  documentFormForLang,
  fenceIdForLang,
  fenceSpecForLang,
  isControlFenceLang,
  isMathFenceLang,
  type FenceDocumentBlock,
} from "@/lib/fence/registry";
import { parseJsonRecord } from "@/lib/fence/json";
import { fenceToCopyText, mapFenceRegions } from "@/lib/markdown/plain";

/** A card shown in the document as its label alone (each fence's `inDocument` row). */
export type DocumentBlock = FenceDocumentBlock;

/** The PDF printer reads markdown and joins a paragraph's lines, so a card's lines end in a hard break. */
function cardLines(text: string): string {
  return text.replace(/([^\n])\n(?=[^\n])/g, "$1  \n");
}

/** A fence that survives as code: its backticks outnumber any run inside it. */
function codeFence(lang: string, body: string): string {
  const longest = Math.max(2, ...[...body.matchAll(/`+/g)].map((run) => run[0].length));
  const marks = "`".repeat(longest + 1);
  return `${marks}${lang}\n${body}\n${marks}`;
}

function answerText(body: string): string {
  const { notation, body: answer } = splitAnswerNotation(body);
  // A chemistry answer, or one written as a sentence with its own $…$, is text.
  if (notation === "chemistry" || answer.includes("$")) return answer;
  return codeFence("math", answer);
}

/** What a picture shows, in its own words: the `alt` a scene or diagram carries for screen readers. */
function cardDescription(body: string): string | null {
  const alt = body.startsWith("{") ? parseJsonRecord(body)?.alt : null;
  return typeof alt === "string" && alt.trim() ? alt.trim() : null;
}

function documentFence(
  lang: string,
  body: string,
  label: (block: DocumentBlock) => string,
): string {
  const trimmed = body.replace(/\n$/, "").trim();
  const id = fenceIdForLang(lang);
  const form = documentFormForLang(lang);
  // A long-division or column sum reads as its worked lines, a quiz as its question.
  if (form === "copyText") return cardLines(fenceToCopyText(lang, body));
  if (form) {
    const description = cardDescription(trimmed);
    return description ? `${label(form)} ${description}` : label(form);
  }
  if (isControlFenceLang(lang)) return "";
  if (id === "answer") return answerText(trimmed);
  if (isMathFenceLang(lang)) return codeFence("math", trimmed);
  // A drafted email, a callout or a list of steps is text the reader reads as it is.
  if (fenceSpecForLang(lang)) return trimmed;
  if (lang.startsWith("callout-")) return trimmed;
  return codeFence(lang, body.replace(/\n$/, ""));
}

/** The reply as the PDF shows it; `label` names a card left out ("[Chart]"). */
export function markdownToDocumentText(markdown: string, label: (block: DocumentBlock) => string): string {
  return mapFenceRegions(
    markdown,
    (prose) => prose,
    (lang, body) => documentFence(lang, body, label),
  )
    .replace(/\n{3,}/g, "\n\n")
    .trim();
}
