/** API response shapes shared by mobile and web. Types only; no client or runtime imports. */

export type PlanId = "free" | "pro";

export type PlanFeature =
  | "all_models"
  | "image_generation"
  | "speech_transcription"
  | "speech_tts"
  | "live_talk";

export type UserVoice =
  | "marin"
  | "cedar"
  | "alloy"
  | "ash"
  | "ballad"
  | "coral"
  | "echo"
  | "sage"
  | "shimmer"
  | "verse";

export type User = {
  id: string;
  email: string;
  name: string | null;
  avatar_url: string | null;
  default_model: string;
  plan: PlanId;
  /** What the plan includes (display only; the server checks every request). */
  features?: PlanFeature[];
  enabled_models: string[] | null;
  /** Three follow-up questions under a reply; on unless the user turned it off. */
  follow_up_suggestions_enabled?: boolean;
  /** Web search (Settings → Data controls); on unless turned off. */
  web_search_enabled?: boolean;
  /** Image search: photo lookups (Settings → Data controls); on unless turned off. */
  image_search_enabled?: boolean;
  /** When the account agreed to what goes to outside AI services; null until it does.
   * Absent only from an older server, which the consent gate lets through. */
  ai_data_consent_at?: string | null;
  response_tone: string;
  /** How many emoji replies use: "off", "some" (the default) or "more". */
  emoji_use?: string;
  memory_enabled: boolean;
  memory_include_sensitive?: boolean;
  push_notifications_enabled: boolean;
  /** Each push kind's own switch, under the master one: to-do reminders, and the engagement
   * pushes (an answer that finished after the phone left, a nudge back after a quiet spell). */
  push_reminders_enabled?: boolean;
  push_engagement_enabled?: boolean;
  /** Live talk's voice; null is the server default. */
  tts_voice?: UserVoice | null;
  /**
   * The reply voice the user picked for Listen, one of `replyVoicesFor(locale)`
   * (features/speech/model/voices.ts); null when they never did or chose "Follow live talk
   * voice". Saving null follows the live talk voice again.
   */
  reply_voice?: string | null;
  /** The voice a reply in the app's language really plays in, picked or not (server-made). */
  reply_voice_heard?: string | null;
  reminder_lead_minutes: number;
  locale: string;
  timezone: string;
  location: string | null;
  /** The Location switch: null until the user has chosen (the phone then asks, by the system sheet). */
  location_enabled: boolean | null;
  custom_instructions: string | null;
  age: number | null;
  country: string | null;
  job: string | null;
  created_at: string;
  sign_in_provider?: "google" | "apple" | "dev" | "email";
  /** Signs in with Apple (alone or beside Google); deleting asks Apple once more. */
  apple_linked?: boolean;
  quiet_hours_enabled?: boolean;
  quiet_hours_start_minute?: number;
  quiet_hours_end_minute?: number;
};

export type Chat = {
  id: string;
  title: string | null;
  model: string;
  pinned: boolean;
  archived?: boolean;
  created_at: string;
  updated_at: string;
};

export type Feedback = "up" | "down" | null;

export type SearchSource = {
  title: string;
  url: string;
  snippet?: string;
};

/** A persisted message. Device-only rendering and optimistic state belong to each client. */
export type Message = {
  id: string;
  role: "user" | "assistant" | "system";
  content: string;
  model: string | null;
  feedback?: Feedback;
  /** Related subject questions for the latest reply. Tap sends the string. */
  related_prompts?: string[] | null;
  search_sources?: SearchSource[];
  /** The reply did not finish (Stop, or cut off). Null when it did. */
  completion?: "interrupted" | "user_stop" | null;
  created_at: string;
};

/** Clients may extend a message with their own local state. */
export type MessagePage<TMessage extends Message = Message> = {
  messages: TMessage[];
  /** Older messages precede the page. */
  has_more: boolean;
  /** Newer messages follow it: a page read around or after a message. */
  has_more_after?: boolean;
};

export type ChatList = {
  pinned: Chat[];
  today: Chat[];
  yesterday: Chat[];
  last_7_days: Chat[];
  this_month: Chat[];
  older: Chat[];
  archived: Chat[];
  /** Older dated chats follow: read them with `cursor`. Absent or null: none. */
  next_cursor?: string | null;
  /** More archived chats than `archived` holds: GET /chats/archived reads on. */
  archived_next_cursor?: string | null;
};

/** Web receives an empty refresh_token; its real token lives in an httpOnly cookie. */
export type AuthResult = {
  access_token: string;
  refresh_token: string;
  user: User;
  csrf_token?: string | null;
};
