/** A link the user made to one of their chats (Settings → Data controls → Shared links). */
export type ShareLink = {
  id: string;
  /** Opens the chat's copy for anyone holding it: in a browser, or in Recall when installed. */
  url: string;
  chat_id: string;
  title: string | null;
  created_at: string;
};

/** One message of a link's copy: what its reader sees, a photo or file as a `[photo]` line. */
export type SharedMessage = {
  role: "user" | "assistant";
  content: string;
};

/** A link's copy of a chat as it was when it was shared (`GET /shares/{id}`). */
export type SharedChat = {
  id: string;
  title: string | null;
  locale: string;
  created_at: string;
  messages: SharedMessage[];
};
