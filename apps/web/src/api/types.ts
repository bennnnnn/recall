export type {
  AuthResult,
  Chat,
  ChatList,
  Message,
  MessagePage,
  SearchSource,
  User,
} from "@recall/api-types";

// SSE wire events consumed by the web client. Mobile normalizes its frames separately.
export type StreamEvent =
  | { type: "start" }
  | { type: "token"; content: string }
  | { type: "status"; phase: string; detail?: string }
  | { type: "reasoning"; content: string }
  | { type: "stream_end"; resolved_model?: string }
  | {
      type: "done";
      message_id?: string;
      final_content?: string;
      search_sources?: string;
      resolved_model?: string;
    }
  | { type: "error"; code?: string; message: string };
