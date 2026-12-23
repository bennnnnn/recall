import type { Message as ApiMessage, MessagePage as ApiMessagePage } from "@/lib/api/contracts";

export type {
  AuthResult,
  Chat,
  ChatList,
  Feedback,
  SearchSource,
  User,
} from "@/lib/api/contracts";

/** A page of a list: pass `next_cursor` back as `cursor` for the next; null after the last. */
export type Page<T> = { items: T[]; next_cursor: string | null };

/** Why a reply got a thumbs down, from the reasons sheet: the API's `MessageFeedbackReason`. */
export type FeedbackReason = "wrong" | "no_answer" | "too_long" | "unclear" | "unsafe";

/** A thumbs down's answer on the reasons sheet: the reasons picked, and the note's words. */
export type FeedbackDetail = { reasons?: readonly FeedbackReason[]; note?: string };

export type MessagePage = ApiMessagePage<Message>;

/** The API message plus this device's rendering and optimistic state. */
export type Message = ApiMessage & {
  /** The commit is still pending. Only an exact server match may replace this row. */
  pendingSaveId?: string;
  /** The server names the chat from this reply (`title_due`): its save's confirmation waits for the title. */
  titleDue?: boolean;
  saveUnconfirmed?: boolean;
  local_image_uri?: string | null;
  local_file_uri?: string | null;
  local_file_name?: string | null;
  local_file_content_type?: string | null;
  /** Client-only FlashList key — stable while `id` changes streaming → persisted. */
  renderKey?: string;
  /** Client-only: image generation stopped or failed (inline card + retry). */
  image_gen_failure?: "canceled" | "failed";
  image_gen_error?: string;
  /** Client-only: refused for a reason a retry meets again (the day's cap, content rules): no Retry. */
  image_gen_refused?: boolean;
  /** Client-only: stream was stopped or the provider died after tokens started. */
  generationStopped?: boolean;
  /** Client-only: the reply came whole (`stream_end`), then the server failed to save it. */
  replyNotSaved?: boolean;
  /**
   * Client-only: the reply's photo was still on its way at `done`; its placeholder shows
   * until the photo comes (`answer_photo`) or this time (ms since epoch) passes.
   */
  photo_pending_until?: number;
};

/** One memory fact. The server also sends its confidence, when it was last confirmed and the
 * chat it came from by id; the phone shows none of them, so it leaves them out. */
export type Memory = {
  id: string;
  type: string;
  /** The memory document this fact belongs to: one of the fixed topics (profile, tech-stack, notes, …). */
  topic?: string;
  text: string;
  sensitivity?: string | null;
  /** The chat the fact was learned in; null once that chat is deleted. */
  source_chat_id?: string | null;
  source_chat_title?: string | null;
  /** The user's message that states the fact, when the server knows it. */
  source_message_id?: string | null;
  created_at: string;
  updated_at: string;
};

export const RECURRENCE_RULES = ["daily", "weekdays", "weekly", "monthly"] as const;
export type RecurrenceRule = (typeof RECURRENCE_RULES)[number];

export type Todo = {
  id: string;
  content: string;
  topic: string;
  checked: boolean;
  due_at: string | null;
  /** False: a date alone, with no time and no reminder; `due_at` is the start of that day.
   * Absent on a row an older server or cache wrote, which has a time. */
  due_has_time?: boolean;
  /** A date alone's day ("2026-11-10") on the user's clock, where the server holds it. The
   * phone shows this day: `due_at` read in the phone's zone can fall on the day before. */
  due_date?: string | null;
  recurrence_rule?: RecurrenceRule | null;
  sort_order: number | null;
  chat_id: string | null;
  created_at: string;
  updated_at: string;
  /** When its reminder goes out, worked out by the server (the lead time, after quiet hours);
   * push sends then, and the phone's own alert is scheduled at it as is. Null: none. */
  notify_at: string | null;
  /** Its checklist, in order. Absent on a row an older server or cache wrote: none. */
  subtasks?: Subtask[];
};

/** One line of a to-do's checklist. */
export type Subtask = { id: string; content: string; checked: boolean };

/** A checklist line as the phone sends it: a new line has no id yet (the server gives it one). */
export type SubtaskInput = { id?: string; content: string; checked: boolean };

/** GET /usage/today. The server also sends the day's input and output tokens, the turn's
 * context budget and window, and `messages_left`; the phone works out what is left from
 * the same two counts a turn's `done` carries (`lib/quota.ts`), so it leaves them out. */
export type Usage = {
  date: string;
  daily_limit: number;
  used_tokens?: number;
  remaining: number;
  /** The day's chat messages: what a plan offers and what the phone shows. */
  messages_used?: number;
  daily_messages?: number;
  /** The plan has no daily message cap (Pro): `daily_messages` is 0 and no count shows. */
  messages_unlimited?: boolean;
};

/** One entry of GET /models. The server also sends prices, quota multipliers and
 * health samples and latency; the phone neither shows nor keeps them, so it leaves them out. */
export type ModelInfo = {
  id: string;
  label: string;
  description: string;
  tier: string;
  plan_access: "free" | "pro";
  available: boolean;
  healthy?: boolean;
};

export type AuthSession = {
  id: string;
  device_label: string | null;
  platform: string | null;
  created_at: string | null;
  last_seen_at: string | null;
  current: boolean;
};
