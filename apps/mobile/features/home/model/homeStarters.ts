/**
 * The home's first-run starters: three ways to begin, for someone who has never chatted. One
 * opens the scanner; the others put a question in the composer, which the user sends or
 * changes. When they show is chat's to say (`features/chat/model/firstRunStarters.ts`): it owns
 * the chat list they wait on.
 */
import type { IconName } from "@/ui/icons/names";

type Starter = {
  key: string;
  icon: IconName;
  /** What the row says; for an `ask`, also the question it puts in the composer. */
  labelKey: string;
  action: "scan" | "ask";
};

/** Homework from a photo, a subject taught step by step, and everyday help. */
export const STARTERS: readonly Starter[] = [
  { key: "scan", icon: "scanner", labelKey: "chat.home.starter_scan", action: "scan" },
  { key: "learn", icon: "graduation-cap", labelKey: "chat.home.starter_learn", action: "ask" },
  { key: "write", icon: "pencil", labelKey: "chat.home.starter_write", action: "ask" },
];
